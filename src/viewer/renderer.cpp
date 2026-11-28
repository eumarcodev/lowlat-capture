#include "renderer.h"

#include "clock.h"
#include "stamp.h"

#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <dxgi1_5.h>
#include <wrl/client.h>

#include <winternl.h>  // NTSTATUS for d3dkmthk.h
#include <d3dkmthk.h>

#include <algorithm>
#include <cstdio>
#include <cstring>

using Microsoft::WRL::ComPtr;

namespace lowlat {
namespace {

std::string hrText(HRESULT hr)
{
    char buf[32];
    std::snprintf(buf, sizeof(buf), "0x%08lX", static_cast<unsigned long>(hr));
    return buf;
}

std::string narrow(const std::wstring& w)
{
    if (w.empty()) return {};
    const int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), int(w.size()), nullptr, 0, nullptr, nullptr);
    std::string s(size_t(n), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), int(w.size()), s.data(), n, nullptr, nullptr);
    return s;
}

constexpr wchar_t kWindowClass[] = L"lowlat-view";

LRESULT CALLBACK viewWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_SETCURSOR:
        if (LOWORD(lp) == HTCLIENT) {
            SetCursor(nullptr);
            return TRUE;
        }
        break;
    case WM_KEYDOWN:
        if (wp == VK_ESCAPE) PostQuitMessage(0);
        return 0;
    case WM_CLOSE:
        PostQuitMessage(0);
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

// Fullscreen triangle; the pixel shader maps window pixels to source pixels (nearest) and
// converts packed YUY2 (one RGBA8 texel = Y0 U Y1 V) to RGB.
constexpr char kShader[] = R"(
Texture2D<float4> yuy2 : register(t0);
cbuffer Params : register(b0) {
    float4 rect;      // video rectangle in window pixels: x, y, w, h
    float4 source;    // source width, height, limited range (1/0), bt709 (1/0)
};
float4 vs(uint id : SV_VertexID) : SV_Position {
    float2 p = float2((id << 1) & 2, id & 2);
    return float4(p * float2(2, -2) + float2(-1, 1), 0, 1);
}
float4 ps(float4 pos : SV_Position) : SV_Target {
    float2 uv = (pos.xy - rect.xy) / rect.zw;
    if (any(uv < 0) || any(uv >= 1)) return float4(0, 0, 0, 1);
    int2 sp = int2(uv * source.xy);
    float4 t = yuy2.Load(int3(sp.x >> 1, sp.y, 0));
    float y = (sp.x & 1) ? t.b : t.r;
    float u = t.g - 128.0 / 255.0;
    float v = t.a - 128.0 / 255.0;
    if (source.z > 0.5) {
        y = (y - 16.0 / 255.0) * (255.0 / 219.0);
        u *= 255.0 / 224.0;
        v *= 255.0 / 224.0;
    }
    float3 rgb;
    if (source.w > 0.5) rgb = float3(y + 1.5748 * v, y - 0.1873 * u - 0.4681 * v, y + 1.8556 * u);
    else                rgb = float3(y + 1.4020 * v, y - 0.3441 * u - 0.7141 * v, y + 1.7720 * u);
    return float4(saturate(rgb), 1);
}
)";

struct Params {
    float rect[4];
    float source[4];
};

} // namespace

std::vector<ViewOutput> enumerateViewOutputs()
{
    std::vector<ViewOutput> result;
    ComPtr<IDXGIFactory1> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return result;
    ComPtr<IDXGIAdapter1> adapter;
    int flat = 0;
    for (UINT a = 0; factory->EnumAdapters1(a, &adapter) != DXGI_ERROR_NOT_FOUND; ++a) {
        DXGI_ADAPTER_DESC1 ad{};
        adapter->GetDesc1(&ad);
        ComPtr<IDXGIOutput> output;
        for (UINT o = 0; adapter->EnumOutputs(o, &output) != DXGI_ERROR_NOT_FOUND; ++o) {
            DXGI_OUTPUT_DESC od{};
            output->GetDesc(&od);
            ViewOutput info;
            info.index = flat++;
            info.adapter = ad.Description;
            info.device = od.DeviceName;
            info.desktop = od.DesktopCoordinates;
            info.primary = od.DesktopCoordinates.left == 0 && od.DesktopCoordinates.top == 0;
            DEVMODEW dm{};
            dm.dmSize = sizeof(dm);
            if (EnumDisplaySettingsW(od.DeviceName, ENUM_CURRENT_SETTINGS, &dm)) info.hz = int(dm.dmDisplayFrequency);
            result.push_back(info);
        }
    }
    return result;
}

struct Renderer::Impl {
    RenderOptions o;
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext1> ctx;
    ComPtr<IDXGISwapChain1> swap;
    ComPtr<ID3D11RenderTargetView> rtv;
    ComPtr<ID3D11Texture2D> texture;
    ComPtr<ID3D11ShaderResourceView> srv;
    ComPtr<ID3D11VertexShader> vs;
    ComPtr<ID3D11PixelShader> ps;
    ComPtr<ID3D11Buffer> params;
    int winW = 0, winH = 0;
    int winTop = 0;          // window top in output coordinates
    int outputHeight = 0;    // active lines of the output
    RECT video{};            // video rectangle in window pixels
    std::vector<stamp::Rect> panel, digits;

    // Raster position of the output, for predicting when the clock row is scanned out.
    D3DKMT_HANDLE kmtAdapter = 0;
    UINT vidPnSource = 0;
    bool haveScanline = false;
    UINT maxScanline = 0;  // highest scanline seen, includes vertical blanking

    ~Impl()
    {
        if (kmtAdapter) {
            D3DKMT_CLOSEADAPTER c{};
            c.hAdapter = kmtAdapter;
            D3DKMTCloseAdapter(&c);
        }
    }
};

Renderer::~Renderer() { destroy(); }

void Renderer::destroy()
{
    if (impl_) {
        if (impl_->ctx) impl_->ctx->ClearState();
        delete impl_;
        impl_ = nullptr;
    }
    if (hwnd_) {
        DestroyWindow(hwnd_);
        hwnd_ = nullptr;
    }
}

bool Renderer::create(const RenderOptions& options, std::string& err)
{
    auto outputs = enumerateViewOutputs();
    const ViewOutput* out = nullptr;
    for (const auto& x : outputs) {
        if (options.output < 0 ? x.primary : x.index == options.output) {
            out = &x;
            break;
        }
    }
    if (!out) {
        err = "no such display output (see `lowlat-view outputs`)";
        return false;
    }
    if (out->hz > 0) periodHns_ = 10'000'000 / out->hz;

    impl_ = new Impl;
    Impl& m = *impl_;
    m.o = options;

    const RECT d = out->desktop;
    const int outW = d.right - d.left;
    const int outH = d.bottom - d.top;
    m.outputHeight = outH;
    m.winW = std::max(64, int(outW * options.windowScale));
    m.winH = std::max(64, int(outH * options.windowScale));
    const int left = d.left + (options.windowScale < 1.0 ? (outW - m.winW) / 2 : 0);
    const int top = d.top + (options.windowScale < 1.0 ? (outH - m.winH) / 2 : 0);
    m.winTop = top - d.top;

    WNDCLASSEXW wc{};
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = viewWndProc;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = kWindowClass;
    wc.hbrBackground = static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH));
    RegisterClassExW(&wc);
    hwnd_ = CreateWindowExW(0, kWindowClass, L"lowlat-view", WS_POPUP | WS_VISIBLE, left, top, m.winW, m.winH, nullptr,
                            nullptr, wc.hInstance, nullptr);
    if (!hwnd_) {
        err = "CreateWindowEx failed";
        return false;
    }
    SetForegroundWindow(hwnd_);
    SetFocus(hwnd_);

    // Device on the adapter that drives the chosen output, so the flip stays on one GPU.
    ComPtr<IDXGIFactory2> factory;
    HRESULT hr = CreateDXGIFactory2(0, IID_PPV_ARGS(&factory));
    if (FAILED(hr)) {
        err = "CreateDXGIFactory2 failed " + hrText(hr);
        return false;
    }
    ComPtr<IDXGIAdapter1> adapter;
    {
        ComPtr<IDXGIAdapter1> a;
        for (UINT i = 0; !adapter && factory->EnumAdapters1(i, &a) != DXGI_ERROR_NOT_FOUND; ++i) {
            ComPtr<IDXGIOutput> o;
            for (UINT j = 0; a->EnumOutputs(j, &o) != DXGI_ERROR_NOT_FOUND; ++j) {
                DXGI_OUTPUT_DESC od{};
                o->GetDesc(&od);
                if (out->device == od.DeviceName) {
                    adapter = a;
                    break;
                }
            }
        }
    }
    ComPtr<IDXGIFactory5> factory5;
    if (SUCCEEDED(factory.As(&factory5))) {
        BOOL allow = FALSE;
        if (SUCCEEDED(factory5->CheckFeatureSupport(DXGI_FEATURE_PRESENT_ALLOW_TEARING, &allow, sizeof(allow))))
            tearing_ = allow != FALSE;
    }

    const D3D_FEATURE_LEVEL levels[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
    ComPtr<ID3D11DeviceContext> ctx;
    hr = D3D11CreateDevice(adapter.Get(), adapter ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE, nullptr, 0,
                           levels, UINT(std::size(levels)), D3D11_SDK_VERSION, &m.device, nullptr, &ctx);
    if (FAILED(hr)) {
        err = "D3D11CreateDevice failed " + hrText(hr);
        return false;
    }
    if (FAILED(ctx.As(&m.ctx))) {
        err = "ID3D11DeviceContext1 not available (needs Windows 8 or later)";
        return false;
    }
    {
        ComPtr<IDXGIDevice1> dxgiDevice;
        if (SUCCEEDED(m.device.As(&dxgiDevice))) dxgiDevice->SetMaximumFrameLatency(1);
    }

    DXGI_SWAP_CHAIN_DESC1 sd{};
    sd.Width = UINT(m.winW);
    sd.Height = UINT(m.winH);
    sd.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    sd.SampleDesc.Count = 1;
    sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    sd.BufferCount = 2;
    sd.Scaling = DXGI_SCALING_NONE;
    sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    sd.AlphaMode = DXGI_ALPHA_MODE_IGNORE;
    sd.Flags = tearing_ ? DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING : 0;
    hr = factory->CreateSwapChainForHwnd(m.device.Get(), hwnd_, &sd, nullptr, nullptr, &m.swap);
    if (FAILED(hr)) {
        err = "CreateSwapChainForHwnd failed " + hrText(hr);
        return false;
    }
    factory->MakeWindowAssociation(hwnd_, DXGI_MWA_NO_ALT_ENTER);
    if (options.present == PresentMode::Tearing && !tearing_) {
        std::fprintf(stderr, "warning: the system does not allow tearing; presenting with Present(0, 0)\n");
    }

    ComPtr<ID3D11Texture2D> back;
    m.swap->GetBuffer(0, IID_PPV_ARGS(&back));
    m.device->CreateRenderTargetView(back.Get(), nullptr, &m.rtv);

    // Packed YUY2 as RGBA8 at half width: R = Y0, G = U, B = Y1, A = V.
    D3D11_TEXTURE2D_DESC td{};
    td.Width = UINT(options.sourceWidth / 2);
    td.Height = UINT(options.sourceHeight);
    td.MipLevels = 1;
    td.ArraySize = 1;
    td.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    td.SampleDesc.Count = 1;
    td.Usage = D3D11_USAGE_DYNAMIC;
    td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hr = m.device->CreateTexture2D(&td, nullptr, &m.texture);
    if (FAILED(hr)) {
        err = "CreateTexture2D failed " + hrText(hr);
        return false;
    }
    m.device->CreateShaderResourceView(m.texture.Get(), nullptr, &m.srv);

    ComPtr<ID3DBlob> vsb, psb, errors;
    hr = D3DCompile(kShader, sizeof(kShader) - 1, "viewer", nullptr, nullptr, "vs", "vs_4_0", 0, 0, &vsb, &errors);
    if (SUCCEEDED(hr))
        hr = D3DCompile(kShader, sizeof(kShader) - 1, "viewer", nullptr, nullptr, "ps", "ps_4_0", 0, 0, &psb, &errors);
    if (FAILED(hr)) {
        err = "shader compile failed: " +
              (errors ? std::string(static_cast<const char*>(errors->GetBufferPointer()), errors->GetBufferSize())
                      : hrText(hr));
        return false;
    }
    m.device->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &m.vs);
    m.device->CreatePixelShader(psb->GetBufferPointer(), psb->GetBufferSize(), nullptr, &m.ps);

    // Fit the source in the window, keeping its aspect ratio.
    const double sa = double(options.sourceWidth) / options.sourceHeight;
    int vw = m.winW, vh = int(m.winW / sa + 0.5);
    if (vh > m.winH) {
        vh = m.winH;
        vw = int(m.winH * sa + 0.5);
    }
    m.video = {(m.winW - vw) / 2, (m.winH - vh) / 2, (m.winW - vw) / 2 + vw, (m.winH - vh) / 2 + vh};

    Params p{{float(m.video.left), float(m.video.top), float(vw), float(vh)},
             {float(options.sourceWidth), float(options.sourceHeight), options.limitedRange ? 1.0f : 0.0f,
              options.bt709 ? 1.0f : 0.0f}};
    D3D11_BUFFER_DESC bd{};
    bd.ByteWidth = sizeof(Params);
    bd.Usage = D3D11_USAGE_IMMUTABLE;
    bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    D3D11_SUBRESOURCE_DATA init{&p, 0, 0};
    m.device->CreateBuffer(&bd, &init, &m.params);

    D3D11_VIEWPORT vp{0, 0, float(m.winW), float(m.winH), 0, 1};
    m.ctx->RSSetViewports(1, &vp);
    m.ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    m.ctx->VSSetShader(m.vs.Get(), nullptr, 0);
    m.ctx->PSSetShader(m.ps.Get(), nullptr, 0);
    m.ctx->PSSetConstantBuffers(0, 1, m.params.GetAddressOf());
    m.ctx->PSSetShaderResources(0, 1, m.srv.GetAddressOf());

    // Native clock: same 10:3 panel as the generator's, left of the captured clock and on its
    // rows, so a tear line cuts both the same way and tools/phone-reader reads it as "native".
    // The two panels must not touch: the phone reader finds each clock as its own dark area.
    if (options.clock) {
        const int dw = std::max(8, vw / 64);
        const auto box = stamp::clockBox(options.sourceWidth, options.sourceHeight);
        const double sx = double(vw) / options.sourceWidth;
        const double sy = double(vh) / options.sourceHeight;
        const int genMid = m.video.top + int((box.top + box.digitWidth) * sy);                 // middle of the captured clock
        const int genPanelLeft = m.video.left + int((box.left - box.digitWidth / 2) * sx);   // left edge of its panel
        const int right = std::max(int(m.video.left) + 10 * dw, genPanelLeft - dw);                 // one digit width of gap
        const int cl = right - 9 * dw - dw / 2;
        const int ct = genMid - dw;
        m.panel.push_back({cl - dw / 2, ct - dw / 2, cl + 9 * dw + dw / 2, ct + 2 * dw + dw / 2});
    }

    // Raster position for the clock prediction.
    D3DKMT_OPENADAPTERFROMGDIDISPLAYNAME oa{};
    wcsncpy_s(oa.DeviceName, out->device.c_str(), _TRUNCATE);
    if (D3DKMTOpenAdapterFromGdiDisplayName(&oa) == 0) {
        m.kmtAdapter = oa.hAdapter;
        m.vidPnSource = oa.VidPnSourceId;
        m.haveScanline = true;
    }

    char mode[200];
    std::snprintf(mode, sizeof(mode), "%s %s, window %dx%d%s, video %dx%d, %d Hz, present %s%s, %s %s range",
                  narrow(out->device).c_str(), narrow(out->adapter).c_str(), m.winW, m.winH,
                  options.windowScale < 1.0 ? " (composed)" : " (covers the output)", vw, vh, out->hz,
                  options.present == PresentMode::Tearing ? "tearing" : "vsync",
                  options.present == PresentMode::Tearing && !tearing_ ? " (not supported)" : "",
                  options.bt709 ? "BT.709" : "BT.601", options.limitedRange ? "limited" : "full");
    describe_ = mode;
    return true;
}

PresentTiming Renderer::presentYuy2(const uint8_t* pixels, int pitch)
{
    PresentTiming t;
    if (!impl_ || !pixels) return t;
    Impl& m = *impl_;

    D3D11_MAPPED_SUBRESOURCE map{};
    if (FAILED(m.ctx->Map(m.texture.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &map))) return t;
    const size_t rowBytes = size_t(m.o.sourceWidth) * 2;
    auto* dst = static_cast<uint8_t*>(map.pData);
    if (map.RowPitch == rowBytes && pitch == int(rowBytes)) {
        std::memcpy(dst, pixels, rowBytes * size_t(m.o.sourceHeight));
    } else {
        for (int y = 0; y < m.o.sourceHeight; ++y)
            std::memcpy(dst + size_t(y) * map.RowPitch, pixels + int64_t(y) * pitch, rowBytes);
    }
    m.ctx->Unmap(m.texture.Get(), 0);
    t.uploadDoneHns = nowHns();

    m.ctx->OMSetRenderTargets(1, m.rtv.GetAddressOf(), nullptr);
    m.ctx->Draw(3, 0);

    if (!m.panel.empty()) {
        // Predict when the clock row reaches the screen: with tearing the new frame starts at the
        // current raster line, so the row shows when the raster next passes it; with vsync it
        // shows in the refresh after the next vblank.
        const int64_t now = nowHns();
        int64_t shown = now;
        const auto& pr = m.panel.front();
        const int row = m.winTop + (pr.top + pr.bottom) / 2;
        if (m.haveScanline) {
            D3DKMT_GETSCANLINE sl{};
            sl.hAdapter = m.kmtAdapter;
            sl.VidPnSourceId = m.vidPnSource;
            if (D3DKMTGetScanLine(&sl) == 0) {
                m.maxScanline = std::max(m.maxScanline, sl.ScanLine);
                const int total = std::max<int>(m.outputHeight, int(m.maxScanline) + 1);
                const double lineHns = double(periodHns_) / total;
                const int cur = sl.InVerticalBlank ? total - 1 : int(sl.ScanLine);
                int lines;
                if (m.o.present == PresentMode::Tearing && tearing_) lines = row > cur ? row - cur : total - cur + row;
                else lines = (total - cur) + row;
                shown = now + int64_t(lines * lineHns);
            }
        } else if (m.o.present == PresentMode::Vsync) {
            shown = now + periodHns_;
        }
        t.clockHns = shown;

        const int dw = (pr.right - pr.left) / 10;
        m.digits.clear();
        stamp::layoutDigits(uint64_t(shown / 10'000) % 10'000'000, 7, pr.left + dw / 2, pr.top + dw / 2, dw, m.digits);
        static_assert(sizeof(stamp::Rect) == sizeof(D3D11_RECT));
        const float black[4] = {0, 0, 0, 1};
        const float white[4] = {1, 1, 1, 1};
        m.ctx->ClearView(m.rtv.Get(), black, reinterpret_cast<const D3D11_RECT*>(m.panel.data()), UINT(m.panel.size()));
        m.ctx->ClearView(m.rtv.Get(), white, reinterpret_cast<const D3D11_RECT*>(m.digits.data()), UINT(m.digits.size()));
    }

    HRESULT hr;
    if (m.o.present == PresentMode::Tearing) hr = m.swap->Present(0, tearing_ ? DXGI_PRESENT_ALLOW_TEARING : 0);
    else hr = m.swap->Present(1, 0);
    t.presentDoneHns = nowHns();
    t.ok = SUCCEEDED(hr);
    if (FAILED(hr)) {
        static int reported = 0;
        if (reported++ < 5) std::fprintf(stderr, "warning: Present failed %s\n", hrText(hr).c_str());
    }
    return t;
}

} // namespace lowlat
