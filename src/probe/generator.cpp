#include "generator.h"

#include "clock.h"
#include "hitch.h"
#include "motion.h"
#include "stamp.h"

#include <d3d11_1.h>
#include <dxgi1_2.h>
#include <wrl/client.h>

#include <algorithm>
#include <cmath>
#include <cstdio>

using Microsoft::WRL::ComPtr;

namespace lowlat {
namespace {

std::string hrText(HRESULT hr)
{
    char buf[32];
    std::snprintf(buf, sizeof(buf), "0x%08lX", static_cast<unsigned long>(hr));
    return buf;
}

LRESULT CALLBACK genWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_SETCURSOR:
        SetCursor(nullptr);
        return TRUE;
    case WM_CLOSE:
        return 0;  // closed by the owner thread only
    default:
        return DefWindowProcW(hwnd, msg, wp, lp);
    }
}

constexpr wchar_t kWindowClass[] = L"lowlat-probe-generator";

void pumpMessages(std::atomic<bool>& quit)
{
    MSG msg;
    while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_KEYDOWN && msg.wParam == VK_ESCAPE) {
            quit = true;
        }
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
}

// Windows lets only the foreground thread hand the focus to another window. When the console that
// started us is not in front (a run started by a script, or right after an earlier run), a plain
// SetForegroundWindow fails, and SetFullscreenState then fails with DXGI_ERROR_NOT_CURRENTLY_AVAILABLE.
// Attaching to the foreground thread's input queue for the call lifts that lock.
void takeForeground(HWND hwnd)
{
    if (GetForegroundWindow() == hwnd) return;
    const HWND fg = GetForegroundWindow();
    const DWORD fgThread = fg ? GetWindowThreadProcessId(fg, nullptr) : 0;
    const DWORD me = GetCurrentThreadId();
    const bool attached = fgThread && fgThread != me && AttachThreadInput(me, fgThread, TRUE);
    BringWindowToTop(hwnd);
    SetForegroundWindow(hwnd);
    SetFocus(hwnd);
    if (attached) AttachThreadInput(me, fgThread, FALSE);
}

} // namespace

std::vector<OutputInfo> enumerateOutputs()
{
    std::vector<OutputInfo> result;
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
            OutputInfo info;
            info.index = flat++;
            info.adapter = ad.Description;
            info.device = od.DeviceName;
            info.desktop = od.DesktopCoordinates;
            DEVMODEW dm{};
            dm.dmSize = sizeof(dm);
            if (EnumDisplaySettingsW(od.DeviceName, ENUM_CURRENT_SETTINGS, &dm)) {
                info.currentWidth = int(dm.dmPelsWidth);
                info.currentHeight = int(dm.dmPelsHeight);
                info.currentHz = int(dm.dmDisplayFrequency);
            }
            result.push_back(info);
        }
    }
    return result;
}

Generator::~Generator() { stop(); }

bool Generator::start(const GenOptions& options, std::string& err)
{
    stop_ = false;
    quit_ = false;
    state_ = 0;
    thread_ = std::thread(&Generator::threadMain, this, options);
    while (state_ == 0) {
        Sleep(1);
    }
    if (state_ == 2) {
        thread_.join();
        std::lock_guard lock(mutex_);
        err = error_;
        return false;
    }
    return true;
}

void Generator::stop()
{
    stop_ = true;
    if (thread_.joinable()) thread_.join();
}

void Generator::fail(const std::string& message)
{
    {
        std::lock_guard lock(mutex_);
        error_ = message;
    }
    state_ = 2;
}

std::string Generator::method() const
{
    std::lock_guard lock(mutex_);
    return method_;
}

std::string Generator::modeText() const
{
    std::lock_guard lock(mutex_);
    return mode_;
}

std::vector<DisplayRecord> Generator::records() const
{
    std::lock_guard lock(mutex_);
    std::vector<DisplayRecord> out = records_;
    std::vector<Known> known = known_;
    std::sort(known.begin(), known.end(), [](const Known& a, const Known& b) { return a.frame < b.frame; });
    known.erase(std::unique(known.begin(), known.end(),
                            [](const Known& a, const Known& b) { return a.frame == b.frame; }),
                known.end());
    const int64_t period = periodHns_;

    for (auto& r : out) {
        if (known.empty()) {
            // No frame statistics: assume the frame shows one refresh after Present returned.
            r.displayHns = r.presentHns + period;
            continue;
        }
        auto it = std::lower_bound(known.begin(), known.end(), r.frame,
                                   [](const Known& k, uint32_t f) { return k.frame < f; });
        if (it != known.end() && it->frame == r.frame) {
            r.displayHns = it->displayHns;
            continue;
        }
        if (it == known.begin() || it == known.end()) continue;
        const Known& a = *(it - 1);
        const Known& b = *it;
        // Interpolate only across a stretch without dropped or repeated refreshes.
        if (b.frame - a.frame == b.refresh - a.refresh) {
            r.displayHns = a.displayHns + int64_t(r.frame - a.frame) * period;
        }
    }
    return out;
}

void Generator::threadMain(GenOptions o)
{
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);

    ComPtr<IDXGIFactory2> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return fail("CreateDXGIFactory1 failed");

    ComPtr<IDXGIAdapter1> adapter;
    ComPtr<IDXGIOutput> output;
    {
        int flat = 0;
        ComPtr<IDXGIAdapter1> a;
        for (UINT ai = 0; !output && factory->EnumAdapters1(ai, &a) != DXGI_ERROR_NOT_FOUND; ++ai) {
            ComPtr<IDXGIOutput> out;
            for (UINT oi = 0; a->EnumOutputs(oi, &out) != DXGI_ERROR_NOT_FOUND; ++oi) {
                if (flat++ == o.output) {
                    adapter = a;
                    output = out;
                    break;
                }
            }
        }
    }
    if (!output) return fail("display output " + std::to_string(o.output) + " not found (see `lowlat-probe list`)");

    DXGI_OUTPUT_DESC od{};
    output->GetDesc(&od);

    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    HRESULT hr = D3D11CreateDevice(adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                                   nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context);
    if (FAILED(hr)) return fail("D3D11CreateDevice failed " + hrText(hr));
    ComPtr<ID3D11DeviceContext1> ctx;
    if (FAILED(context.As(&ctx))) return fail("ID3D11DeviceContext1 not available");
    {
        ComPtr<IDXGIDevice1> dxgiDevice;
        if (SUCCEEDED(device.As(&dxgiDevice))) dxgiDevice->SetMaximumFrameLatency(1);
    }

    const HINSTANCE inst = GetModuleHandleW(nullptr);
    WNDCLASSEXW wc{};
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = genWndProc;
    wc.hInstance = inst;
    wc.lpszClassName = kWindowClass;
    wc.hbrBackground = static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH));
    RegisterClassExW(&wc);  // fails harmlessly if already registered

    RECT r = od.DesktopCoordinates;
    if (!o.exclusive && o.windowScale > 0.0 && o.windowScale < 1.0) {
        const LONG fullH = r.bottom - r.top;
        r.right = r.left + LONG((r.right - r.left) * o.windowScale);
        if (o.windowBottom) {
            r.top = r.bottom - LONG(fullH * o.windowScale);
        } else {
            r.bottom = r.top + LONG(fullH * o.windowScale);
        }
    }
    // A borderless helper window (the phone-test counter) must never take the focus: an
    // exclusive-fullscreen generator on another display leaves fullscreen when it loses focus.
    const DWORD exStyle = o.exclusive ? WS_EX_TOPMOST : (WS_EX_TOPMOST | WS_EX_NOACTIVATE);
    HWND hwnd = CreateWindowExW(exStyle, kWindowClass, L"lowlat-probe", WS_POPUP | WS_VISIBLE, r.left, r.top,
                                r.right - r.left, r.bottom - r.top, nullptr, nullptr, inst, nullptr);
    if (!hwnd) return fail("CreateWindowEx failed");
    if (o.exclusive) takeForeground(hwnd);
    pumpMessages(quit_);

    int bw = r.right - r.left;
    int bh = r.bottom - r.top;
    DXGI_SWAP_CHAIN_DESC1 sd{};
    sd.Width = UINT(bw);
    sd.Height = UINT(bh);
    sd.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    sd.SampleDesc.Count = 1;
    sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    sd.BufferCount = 2;
    sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    sd.Flags = DXGI_SWAP_CHAIN_FLAG_ALLOW_MODE_SWITCH;

    ComPtr<IDXGISwapChain1> swap;
    hr = factory->CreateSwapChainForHwnd(device.Get(), hwnd, &sd, nullptr, nullptr, &swap);
    if (FAILED(hr)) {
        DestroyWindow(hwnd);
        return fail("CreateSwapChainForHwnd failed " + hrText(hr));
    }
    factory->MakeWindowAssociation(hwnd, DXGI_MWA_NO_ALT_ENTER);

    bool exclusive = false;
    std::string modeNote;
    if (o.exclusive) {
        DXGI_MODE_DESC want{};
        want.Width = UINT(o.width);
        want.Height = UINT(o.height);
        // NTSC-style rates (59.94, 29.97, 119.88) are N*1000/1001.
        const double ntsc = o.refreshHz * 1001.0 / 1000.0;
        if (std::abs(ntsc - std::round(ntsc)) < 0.01 && std::abs(o.refreshHz - std::round(o.refreshHz)) > 0.01) {
            want.RefreshRate = {UINT(std::round(ntsc)) * 1000, 1001};
        } else {
            want.RefreshRate = {UINT(std::round(o.refreshHz * 1000.0)), 1000};
        }
        want.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
        DXGI_MODE_DESC got{};
        hr = output->FindClosestMatchingMode(&want, &got, device.Get());
        if (SUCCEEDED(hr)) {
            swap->ResizeTarget(&got);
            pumpMessages(quit_);
            // The focus can take a moment to arrive; retry only the "not available" case.
            for (int attempt = 0; attempt < 8; ++attempt) {
                takeForeground(hwnd);
                pumpMessages(quit_);
                hr = swap->SetFullscreenState(TRUE, output.Get());
                if (hr != DXGI_ERROR_NOT_CURRENTLY_AVAILABLE) break;
                Sleep(250);
            }
            if (SUCCEEDED(hr)) {
                pumpMessages(quit_);
                DXGI_MODE_DESC again = got;
                again.RefreshRate = {0, 0};
                swap->ResizeTarget(&again);
                hr = swap->ResizeBuffers(0, got.Width, got.Height, DXGI_FORMAT_UNKNOWN, sd.Flags);
                if (SUCCEEDED(hr)) {
                    exclusive = true;
                    bw = int(got.Width);
                    bh = int(got.Height);
                    periodHns_ = int64_t(10'000'000.0 * got.RefreshRate.Denominator / got.RefreshRate.Numerator + 0.5);
                    char buf[96];
                    std::snprintf(buf, sizeof(buf), "%ux%u@%.3f exclusive", got.Width, got.Height,
                                  double(got.RefreshRate.Numerator) / got.RefreshRate.Denominator);
                    modeNote = buf;
                } else {
                    swap->SetFullscreenState(FALSE, nullptr);
                }
            }
        }
        if (!exclusive) {
            std::fprintf(stderr, "warning: exclusive fullscreen failed (%s); using a borderless window\n",
                         hrText(hr).c_str());
        }
    }
    if (!exclusive) {
        DEVMODEW dm{};
        dm.dmSize = sizeof(dm);
        int hz = 60;
        if (EnumDisplaySettingsW(od.DeviceName, ENUM_CURRENT_SETTINGS, &dm) && dm.dmDisplayFrequency > 1) {
            hz = int(dm.dmDisplayFrequency);
        }
        periodHns_ = 10'000'000 / hz;
        char buf[96];
        std::snprintf(buf, sizeof(buf), "%dx%d@%d borderless window", bw, bh, hz);
        modeNote = buf;
    }

    ComPtr<ID3D11Texture2D> backBuffer;
    ComPtr<ID3D11RenderTargetView> rtv;
    swap->GetBuffer(0, IID_PPV_ARGS(&backBuffer));
    hr = device->CreateRenderTargetView(backBuffer.Get(), nullptr, &rtv);
    if (FAILED(hr)) {
        if (exclusive) swap->SetFullscreenState(FALSE, nullptr);
        DestroyWindow(hwnd);
        return fail("CreateRenderTargetView failed " + hrText(hr));
    }

    // Moving content (--motion): the scene and the object as textures, copied into the back buffer
    // every refresh. Without --motion none of this exists and the picture is the grey one.
    ComPtr<ID3D11Texture2D> sceneTex, objectTex;
    int objectSize = 0;
    if (o.motionPixelsPerSecond > 0) {
        auto upload = [&](const motion::Image& img, ComPtr<ID3D11Texture2D>& tex) {
            D3D11_TEXTURE2D_DESC td{};
            td.Width = UINT(img.width);
            td.Height = UINT(img.height);
            td.MipLevels = 1;
            td.ArraySize = 1;
            td.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
            td.SampleDesc.Count = 1;
            td.Usage = D3D11_USAGE_IMMUTABLE;
            td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
            D3D11_SUBRESOURCE_DATA init{img.bgra.data(), UINT(img.width * 4), 0};
            return device->CreateTexture2D(&td, &init, &tex);
        };
        objectSize = std::max(16, bh / 5);
        hr = upload(motion::makeScene(bw, bh), sceneTex);
        if (SUCCEEDED(hr)) hr = upload(motion::makeObject(objectSize), objectTex);
        if (FAILED(hr)) {
            if (exclusive) swap->SetFullscreenState(FALSE, nullptr);
            DestroyWindow(hwnd);
            return fail("creating the motion textures failed " + hrText(hr));
        }
        char buf[64];
        std::snprintf(buf, sizeof(buf), ", motion %.0f px/s", o.motionPixelsPerSecond);
        modeNote += buf;
    }
    const double contentFps = o.refreshHz / double(o.holdRefreshes > 1 ? o.holdRefreshes : 1);

    {
        std::lock_guard lock(mutex_);
        mode_ = modeNote;
        records_.clear();
        records_.reserve(1 << 16);
        known_.clear();
        known_.reserve(1 << 16);
    }
    state_ = 1;

    const float gray[4] = {0.5f, 0.5f, 0.5f, 1.0f};
    const float white[4] = {1.0f, 1.0f, 1.0f, 1.0f};
    const float black[4] = {0.0f, 0.0f, 0.0f, 1.0f};
    std::vector<stamp::Rect> whites, blacks, panel, digits;
    uint64_t occluded = 0;
    int presentErrors = 0;
    int64_t lastKnownDisplay = 0;
    uint32_t lastKnownFrame = 0;
    int64_t lastPresent = nowHns();

    auto toD3D = [](const std::vector<stamp::Rect>& v) {
        static_assert(sizeof(stamp::Rect) == sizeof(D3D11_RECT));
        return reinterpret_cast<const D3D11_RECT*>(v.data());
    };

    while (!stop_) {
        pumpMessages(quit_);

        UINT lastCount = 0;
        swap->GetLastPresentCount(&lastCount);
        const uint32_t frame = lastCount + 1;
        const int64_t period = periodHns_;
        const int64_t predicted = lastKnownDisplay ? lastKnownDisplay + int64_t(frame - lastKnownFrame) * period
                                                   : lastPresent + period;

        whites.clear();
        blacks.clear();
        panel.clear();
        digits.clear();
        // Content held for o.holdRefreshes refreshes: the stamp, clock and frame number of the first
        // refresh of the group (frames are counted from 1).
        const int64_t hold = o.holdRefreshes > 1 ? o.holdRefreshes : 1;
        // With hitches a picture is shown a refresh longer and the next a refresh shorter (hitch.h).
        const int64_t hitchShown = hitch::effective(int64_t(frame), hitch::Schedule{o.hitchEvery, o.hitchPair}, hold);
        const uint32_t content = uint32_t((hitchShown - 1) / hold * hold + 1);
        // Every refresh of a picture shows the time it was first shown, so a held picture repeats exactly.
        const int64_t first = hitch::firstShown(int64_t(content), hitch::Schedule{o.hitchEvery, o.hitchPair}, hold);
        const int64_t contentShown = predicted - (int64_t(frame) - first) * period;
        if (o.stamps) stamp::layout(content, bw, bh, whites, blacks);
        if (o.clock) {
            const auto box = stamp::clockBox(bw, bh);
            const int dw = box.digitWidth;
            const int left = box.left;
            const int top = box.top;
            panel.push_back({left - dw / 2, top - dw / 2, left + 9 * dw + dw / 2, top + 2 * dw + dw / 2});
            stamp::layoutDigits(uint64_t(contentShown / 10'000) % 10'000'000, 7, left, top, dw, digits);
            // Frame number, smaller, under the clock.
            const int fw = bw / 40;
            const int fleft = (bw - 8 * fw) / 2;
            const int ftop = top + 3 * dw;
            panel.push_back({fleft - fw / 2, ftop - fw / 2, fleft + 8 * fw + fw / 2, ftop + 2 * fw + fw / 2});
            stamp::layoutDigits(content % 1'000'000, 6, fleft, ftop, fw, digits);
        }

        if (sceneTex) {
            const auto p = motion::place((content - 1) / uint64_t(hold), contentFps, o.motionPixelsPerSecond, bw, bh,
                                         objectSize);
            // The scene from column panOffset to its end at the left, then its start after it.
            const D3D11_BOX right{UINT(p.panOffset), 0, 0, UINT(bw), UINT(bh), 1};
            ctx->CopySubresourceRegion(backBuffer.Get(), 0, 0, 0, 0, sceneTex.Get(), 0, &right);
            if (p.panOffset > 0) {
                const D3D11_BOX left{0, 0, 0, UINT(p.panOffset), UINT(bh), 1};
                ctx->CopySubresourceRegion(backBuffer.Get(), 0, UINT(bw - p.panOffset), 0, 0, sceneTex.Get(), 0, &left);
            }
            ctx->CopySubresourceRegion(backBuffer.Get(), 0, UINT(p.objectX), UINT(p.objectY), 0, objectTex.Get(), 0,
                                       nullptr);
        } else {
            ctx->ClearView(rtv.Get(), gray, nullptr, 0);
        }
        if (!panel.empty()) ctx->ClearView(rtv.Get(), black, toD3D(panel), UINT(panel.size()));
        if (!digits.empty()) ctx->ClearView(rtv.Get(), white, toD3D(digits), UINT(digits.size()));
        if (!whites.empty()) ctx->ClearView(rtv.Get(), white, toD3D(whites), UINT(whites.size()));
        if (!blacks.empty()) ctx->ClearView(rtv.Get(), black, toD3D(blacks), UINT(blacks.size()));

        hr = swap->Present(1, 0);
        const int64_t presented = nowHns();
        lastPresent = presented;
        if (hr == DXGI_STATUS_OCCLUDED) {
            ++occluded;
            // Exclusive fullscreen is dropped when another window takes the focus. Try to get
            // it back about twice a second, so a long phone test survives clicks elsewhere.
            if (exclusive && occluded % 100 == 1) {
                BOOL isFull = FALSE;
                swap->GetFullscreenState(&isFull, nullptr);
                if (!isFull) {
                    ShowWindow(hwnd, SW_RESTORE);
                    SetForegroundWindow(hwnd);
                    pumpMessages(quit_);
                    const HRESULT fs = swap->SetFullscreenState(TRUE, output.Get());
                    if (SUCCEEDED(fs)) {
                        pumpMessages(quit_);
                        rtv.Reset();
                        backBuffer.Reset();
                        ctx->ClearState();
                        ctx->Flush();
                        const HRESULT rb = swap->ResizeBuffers(0, UINT(bw), UINT(bh), DXGI_FORMAT_UNKNOWN, sd.Flags);
                        swap->GetBuffer(0, IID_PPV_ARGS(&backBuffer));
                        device->CreateRenderTargetView(backBuffer.Get(), nullptr, &rtv);
                        std::fprintf(stderr, "note: exclusive fullscreen restored (resize %s)\n", hrText(rb).c_str());
                    } else {
                        std::fprintf(stderr, "note: could not re-enter fullscreen (%s)\n", hrText(fs).c_str());
                    }
                }
            }
            Sleep(5);
            continue;
        }
        if (FAILED(hr)) {
            // Device removed/reset ends the run; other errors (for example while a fullscreen
            // switch is in progress) are retried.
            std::fprintf(stderr, "warning: Present failed %s\n", hrText(hr).c_str());
            if (hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET || ++presentErrors > 200) break;
            Sleep(10);
            continue;
        }

        DXGI_FRAME_STATISTICS st{};
        const bool haveStats = SUCCEEDED(swap->GetFrameStatistics(&st)) && st.PresentCount != 0;
        std::lock_guard lock(mutex_);
        records_.push_back({frame, presented, 0});
        if (haveStats) {
            ++statsOk_;
            const int64_t sync = qpcToHns(st.SyncQPCTime.QuadPart);
            const int64_t shown = sync + (int64_t(st.PresentRefreshCount) - int64_t(st.SyncRefreshCount)) * period;
            known_.push_back({st.PresentCount, st.PresentRefreshCount, shown});
            lastKnownDisplay = shown;
            lastKnownFrame = st.PresentCount;
        }
    }

    {
        std::lock_guard lock(mutex_);
        method_ = statsOk_ ? "DXGI frame statistics (SyncQPCTime)" : "Present() return + 1 refresh (approximate)";
        if (occluded) method_ += ", occluded " + std::to_string(occluded) + " times";
    }
    if (exclusive) swap->SetFullscreenState(FALSE, nullptr);
    rtv.Reset();
    backBuffer.Reset();
    swap.Reset();
    DestroyWindow(hwnd);
    pumpMessages(quit_);
}

} // namespace lowlat
