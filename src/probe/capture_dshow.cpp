// DirectShow backend: capture filter -> Sample Grabber -> Null Renderer, with
// the graph clock removed so nothing waits on presentation times. This is the
// path OBS Studio's "Video Capture Device" source uses.
#include "capture.h"

#include "clock.h"

#include <dshow.h>
#include <wrl/client.h>

#include <atomic>
#include <cmath>
#include <cstdio>
#include <vector>

using Microsoft::WRL::ComPtr;

// qedit.h is no longer in the Windows SDK; qedit.dll still ships with Windows.
MIDL_INTERFACE("0579154A-2B53-4994-B0D0-E773148EFF85")
ISampleGrabberCB : public IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SampleCB(double sampleTime, IMediaSample* sample) = 0;
    virtual HRESULT STDMETHODCALLTYPE BufferCB(double sampleTime, BYTE* buffer, long length) = 0;
};

MIDL_INTERFACE("6B652FFF-11FE-4fce-92AD-0266B5D7C78F")
ISampleGrabber : public IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetOneShot(BOOL oneShot) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetMediaType(const AM_MEDIA_TYPE* type) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetConnectedMediaType(AM_MEDIA_TYPE* type) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetBufferSamples(BOOL bufferThem) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentBuffer(long* size, long* buffer) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentSample(IMediaSample** sample) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetCallback(ISampleGrabberCB* callback, long whichMethod) = 0;
};

namespace lowlat {
namespace {

constexpr CLSID kClsidSampleGrabber = {0xC1F400A0, 0x3F08, 0x11d3, {0x9F, 0x0B, 0x00, 0x60, 0x08, 0x03, 0x9E, 0x37}};
constexpr CLSID kClsidNullRenderer = {0xC1F400A4, 0x3F08, 0x11d3, {0x9F, 0x0B, 0x00, 0x60, 0x08, 0x03, 0x9E, 0x37}};

void freeMediaType(AM_MEDIA_TYPE& mt)
{
    if (mt.cbFormat) CoTaskMemFree(mt.pbFormat);
    mt.cbFormat = 0;
    mt.pbFormat = nullptr;
    if (mt.pUnk) {
        mt.pUnk->Release();
        mt.pUnk = nullptr;
    }
}

void deleteMediaType(AM_MEDIA_TYPE* mt)
{
    if (!mt) return;
    freeMediaType(*mt);
    CoTaskMemFree(mt);
}

class GrabberCallback final : public ISampleGrabberCB {
public:
    GrabberCallback(FrameSink sink, CaptureOptions options, PixelLayout layout, int stride)
        : sink_(std::move(sink)), options_(std::move(options)), layout_(layout), stride_(stride) {}

    STDMETHODIMP QueryInterface(REFIID riid, void** out) override
    {
        if (riid == IID_IUnknown || riid == __uuidof(ISampleGrabberCB)) {
            *out = static_cast<ISampleGrabberCB*>(this);
            AddRef();
            return S_OK;
        }
        *out = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++refs_; }
    STDMETHODIMP_(ULONG) Release() override
    {
        const ULONG r = --refs_;
        if (r == 0) delete this;
        return r;
    }

    STDMETHODIMP SampleCB(double, IMediaSample* sample) override
    {
        CapturedFrame f;
        f.arrivalHns = nowHns();
        REFERENCE_TIME start = 0, end = 0;
        if (SUCCEEDED(sample->GetTime(&start, &end))) f.sampleTimeHns = start;
        if (options_.decodeStamps) {
            BYTE* p = nullptr;
            if (SUCCEEDED(sample->GetPointer(&p)) && p) {
                decodeStamps({p, stride_, options_.width, options_.height, layout_}, f);
            }
        }
        if (enabled_) sink_(f);
        return S_OK;
    }
    STDMETHODIMP BufferCB(double, BYTE*, long) override { return E_NOTIMPL; }

    std::atomic<bool> enabled_{true};

private:
    std::atomic<ULONG> refs_{1};
    FrameSink sink_;
    CaptureOptions options_;
    PixelLayout layout_;
    int stride_;
};

class DshowBackend final : public CaptureBackend {
public:
    ~DshowBackend() override { stop(); }

    bool start(const CaptureOptions& o, FrameSink sink, std::string& err) override
    {
        options_ = o;
        ComPtr<IBaseFilter> capture;
        std::wstring name;
        if (!findDevice(o.device, capture, name)) {
            err = "no DirectShow video device matches \"" + narrowUtf8(o.device) + "\"";
            return false;
        }

        HRESULT hr = CoCreateInstance(CLSID_FilterGraph, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&graph_));
        if (FAILED(hr)) return failed(err, "FilterGraph", hr);
        ComPtr<ICaptureGraphBuilder2> builder;
        hr = CoCreateInstance(CLSID_CaptureGraphBuilder2, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&builder));
        if (FAILED(hr)) return failed(err, "CaptureGraphBuilder2", hr);
        builder->SetFiltergraph(graph_.Get());
        graph_->AddFilter(capture.Get(), L"capture");

        // Choose the capture pin format.
        const bool mjpeg = (o.format == "mjpeg" || o.format == "mjpg");
        const GUID wanted = mjpeg ? MEDIASUBTYPE_MJPG : (o.format == "nv12" ? MEDIASUBTYPE_NV12 : MEDIASUBTYPE_YUY2);
        ComPtr<IAMStreamConfig> config;
        hr = builder->FindInterface(&PIN_CATEGORY_CAPTURE, &MEDIATYPE_Video, capture.Get(), IID_PPV_ARGS(&config));
        if (FAILED(hr)) return failed(err, "IAMStreamConfig", hr);
        int count = 0, size = 0;
        config->GetNumberOfCapabilities(&count, &size);
        std::vector<BYTE> caps(size_t(size > 0 ? size : 1));
        bool set = false;
        for (int i = 0; i < count && !set; ++i) {
            AM_MEDIA_TYPE* mt = nullptr;
            if (FAILED(config->GetStreamCaps(i, &mt, caps.data()))) continue;
            if (mt->subtype == wanted && mt->formattype == FORMAT_VideoInfo && mt->cbFormat >= sizeof(VIDEOINFOHEADER)) {
                auto* vih = reinterpret_cast<VIDEOINFOHEADER*>(mt->pbFormat);
                if (vih->bmiHeader.biWidth == o.width && std::abs(vih->bmiHeader.biHeight) == o.height) {
                    vih->AvgTimePerFrame = 10'000'000 / o.fps;
                    set = SUCCEEDED(config->SetFormat(mt));
                }
            }
            deleteMediaType(mt);
        }
        if (!set) {
            err = "the device has no " + o.format + " " + std::to_string(o.width) + "x" + std::to_string(o.height) +
                  " DirectShow format";
            return false;
        }

        ComPtr<IBaseFilter> grabberFilter;
        hr = CoCreateInstance(kClsidSampleGrabber, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&grabberFilter));
        if (FAILED(hr)) return failed(err, "Sample Grabber (qedit.dll)", hr);
        ComPtr<ISampleGrabber> grabber;
        grabberFilter.As(&grabber);
        AM_MEDIA_TYPE want{};
        want.majortype = MEDIATYPE_Video;
        want.subtype = (wanted == MEDIASUBTYPE_NV12) ? MEDIASUBTYPE_NV12 : MEDIASUBTYPE_YUY2;  // MJPEG is decoded upstream
        grabber->SetMediaType(&want);
        grabber->SetOneShot(FALSE);
        grabber->SetBufferSamples(FALSE);
        graph_->AddFilter(grabberFilter.Get(), L"grabber");

        ComPtr<IBaseFilter> nullRenderer;
        hr = CoCreateInstance(kClsidNullRenderer, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&nullRenderer));
        if (FAILED(hr)) return failed(err, "Null Renderer", hr);
        graph_->AddFilter(nullRenderer.Get(), L"null");

        hr = builder->RenderStream(&PIN_CATEGORY_CAPTURE, &MEDIATYPE_Video, capture.Get(), grabberFilter.Get(), nullRenderer.Get());
        if (FAILED(hr)) return failed(err, "RenderStream", hr);

        AM_MEDIA_TYPE connected{};
        grabber->GetConnectedMediaType(&connected);
        const PixelLayout layout = (connected.subtype == MEDIASUBTYPE_NV12) ? PixelLayout::Nv12 : PixelLayout::Yuy2;
        const int stride = (layout == PixelLayout::Nv12) ? o.width : o.width * 2;
        freeMediaType(connected);

        callback_ = new GrabberCallback(std::move(sink), o, layout, stride);
        grabber->SetCallback(callback_, 0);  // 0 = SampleCB
        grabber_ = grabber;

        // No reference clock: deliver every sample as soon as it arrives.
        ComPtr<IMediaFilter> mediaFilter;
        if (SUCCEEDED(graph_.As(&mediaFilter))) mediaFilter->SetSyncSource(nullptr);

        graph_.As(&control_);
        hr = control_->Run();
        if (FAILED(hr)) return failed(err, "IMediaControl::Run", hr);

        describe_ = "dshow: " + narrowUtf8(name) + " " + (mjpeg ? "MJPG" : (wanted == MEDIASUBTYPE_NV12 ? "NV12" : "YUY2")) +
                    " " + std::to_string(o.width) + "x" + std::to_string(o.height) + "@" + std::to_string(o.fps) + " -> " +
                    (layout == PixelLayout::Nv12 ? "NV12" : "YUY2");
        return true;
    }

    void stop() override
    {
        if (callback_) callback_->enabled_ = false;
        if (control_) {
            control_->Stop();
            control_.Reset();
        }
        if (grabber_) {
            grabber_->SetCallback(nullptr, 0);
            grabber_.Reset();
        }
        graph_.Reset();
        if (callback_) {
            callback_->Release();
            callback_ = nullptr;
        }
    }

    std::string describe() const override { return describe_; }

private:
    static bool failed(std::string& err, const char* what, HRESULT hr)
    {
        char buf[160];
        std::snprintf(buf, sizeof(buf), "%s failed (0x%08lX)", what, static_cast<unsigned long>(hr));
        err = buf;
        return false;
    }

    static bool findDevice(const std::wstring& match, ComPtr<IBaseFilter>& filter, std::wstring& name)
    {
        ComPtr<ICreateDevEnum> devEnum;
        if (FAILED(CoCreateInstance(CLSID_SystemDeviceEnum, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&devEnum)))) return false;
        ComPtr<IEnumMoniker> monikers;
        if (devEnum->CreateClassEnumerator(CLSID_VideoInputDeviceCategory, &monikers, 0) != S_OK) return false;
        ComPtr<IMoniker> m;
        while (monikers->Next(1, &m, nullptr) == S_OK) {
            ComPtr<IPropertyBag> bag;
            if (SUCCEEDED(m->BindToStorage(nullptr, nullptr, IID_PPV_ARGS(&bag)))) {
                VARIANT v;
                VariantInit(&v);
                if (SUCCEEDED(bag->Read(L"FriendlyName", &v, nullptr)) && v.vt == VT_BSTR) {
                    std::wstring n = v.bstrVal;
                    VariantClear(&v);
                    if (containsNoCase(n, match) && SUCCEEDED(m->BindToObject(nullptr, nullptr, IID_PPV_ARGS(&filter)))) {
                        name = n;
                        return true;
                    }
                }
            }
            m.Reset();
        }
        return false;
    }

    CaptureOptions options_;
    ComPtr<IGraphBuilder> graph_;
    ComPtr<IMediaControl> control_;
    ComPtr<ISampleGrabber> grabber_;
    GrabberCallback* callback_ = nullptr;
    std::string describe_;
};

} // namespace

std::unique_ptr<CaptureBackend> makeDirectShowBackend() { return std::make_unique<DshowBackend>(); }

} // namespace lowlat
