import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Camera,
  ChevronDown,
  ChevronUp,
  FileVideo,
  Heart,
  Plus,
  Save
} from 'lucide-react';
import CameraFeed from './components/CameraFeed.jsx';
import WaveformChart from './components/WaveformChart.jsx';
import { NeuralRppgRunner, probeNeuralRuntime } from './rppg/neuralRppg.js';

const INITIAL_METRICS = {
  bpm: null,
  instantBpm: null,
  confidence: 0,
  fps: 0,
  trackingState: 'idle',
  statusMessage: 'Ready to scan',
  activeMethod: 'pos',
  methodEstimates: {
    pos: { bpm: null, sqi: 0 },
    chrom: { bpm: null, sqi: 0 },
    omit: { bpm: null, sqi: 0 },
    lgi: { bpm: null, sqi: 0 },
    jade_ica: { bpm: null, sqi: 0 },
    pca: { bpm: null, sqi: 0 },
    green: { bpm: null, sqi: 0 },
    neural: { bpm: null, sqi: 0 }
  },
  roiQualities: { forehead: 0, leftCheek: 0, rightCheek: 0 },
  waveform: [],
  rawGreenWaveform: [],
  spectrum: [],
  hrvRmssdMs: null,
  hrvSdnnMs: null,
  meanIbiMs: null,
  hrvWindowSeconds: 0,
  sessionMinBpm: null,
  sessionMeanBpm: null,
  sessionMaxBpm: null,
  bufferProgress: 0,
  windowSeconds: 0
};

const ALGORITHMS = [
  { id: 'auto', label: 'Auto' },
  { id: 'pos', label: 'POS' },
  { id: 'chrom', label: 'CHROM' },
  { id: 'omit', label: 'OMIT' },
  { id: 'lgi', label: 'LGI' },
  { id: 'jade_ica', label: 'JADE ICA' },
  { id: 'pca', label: 'PCA' },
  { id: 'green', label: 'Green' },
  { id: 'neural', label: 'Neural' }
];

const METHOD_SHORT_LABELS = {
  auto: 'Auto Consensus',
  pos: 'POS',
  chrom: 'CHROM',
  omit: 'OMIT',
  lgi: 'LGI',
  jade_ica: 'JADE ICA',
  pca: 'PCA',
  green: 'Green',
  neural: 'Neural'
};

function getSimpleStateLabel(metrics) {
  if (metrics.bpm !== null && metrics.trackingState === 'locked') {
    return { label: 'Locked', cls: 'border-emerald-200 bg-emerald-50 text-emerald-700' };
  }
  if (metrics.trackingState === 'hold_still' || metrics.trackingState === 'low_light') {
    return { label: 'Hold still…', cls: 'border-amber-200 bg-amber-50 text-amber-700' };
  }
  if (metrics.trackingState === 'calibrating' || metrics.bufferProgress > 0) {
    return { label: 'Hold still…', cls: 'border-red-200 bg-red-50 text-red-700' };
  }
  return { label: 'Ready', cls: 'border-slate-200 bg-slate-100 text-slate-600' };
}

function getSignalQualityMeta(sqi) {
  const val = Number(sqi || 0);
  if (val >= 70) {
    return { label: 'Strong', barCls: 'bg-emerald-500', textCls: 'text-emerald-700' };
  }
  if (val >= 40) {
    return { label: 'Good', barCls: 'bg-amber-500', textCls: 'text-amber-700' };
  }
  return { label: 'Poor', barCls: 'bg-rose-400', textCls: 'text-rose-700' };
}

function postToParent(payload) {
  if (typeof window === 'undefined' || window.parent === window) return;
  try {
    window.parent.postMessage(payload, window.location.origin);
  } catch {
    // Ignore cross-origin postMessage restrictions
  }
}

function publishTelemetryToParent(metrics) {
  postToParent({
    type: 'pulse-studio:telemetry',
    bpm: metrics.bpm,
    instantBpm: metrics.instantBpm,
    sqi: metrics.confidence,
    method: metrics.activeMethod ? metrics.activeMethod.toUpperCase() : 'AUTO',
    trackingState: metrics.trackingState,
    hrvRmssdMs: metrics.hrvRmssdMs,
    hrvSdnnMs: metrics.hrvSdnnMs,
    meanIbiMs: metrics.meanIbiMs
  });
}

export default function App() {
  const rootRef = useRef(null);
  const cameraFeedRef = useRef(null);
  const workerRef = useRef(null);
  const neuralRunnerRef = useRef(new NeuralRppgRunner());
  const sessionStartRef = useRef(null);
  const lastLogRef = useRef(0);
  const lastSessionPushRef = useRef(0);
  const latestBpmRef = useRef(null);

  const [sourceMode, setSourceMode] = useState('camera');
  const [videoFileName, setVideoFileName] = useState(null);
  const [algMode, setAlgMode] = useState('auto');
  const [engineExpanded, setEngineExpanded] = useState(false);
  const [metrics, setMetrics] = useState(INITIAL_METRICS);

  // Manual heart rate entry inline form
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualBpm, setManualBpm] = useState('');
  const [manualRef, setManualRef] = useState('');
  const [manualError, setManualError] = useState('');

  const [latestSaved, setLatestSaved] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saveNotice, setSaveNotice] = useState('');
  const [neuralStatus, setNeuralStatus] = useState({
    loaded: false,
    backend: 'none',
    runtimeLabel: 'WebGPU',
    modelName: '',
    width: 72,
    height: 72,
    error: ''
  });

  useEffect(() => {
    probeNeuralRuntime().then((cap) => {
      setNeuralStatus((prev) => ({
        ...prev,
        runtimeLabel: cap.label
      }));
    });
  }, []);

  // Auto-resize iframe height to match content cleanly with zero inner scrollbar
  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof window === 'undefined' || window.parent === window) return undefined;

    const sendHeight = () => {
      const h = Math.ceil(el.getBoundingClientRect().height);
      if (h > 100) {
        postToParent({ type: 'pulse-scan:resize', height: h + 2 });
      }
    };

    sendHeight();
    const ro = new ResizeObserver(sendHeight);
    ro.observe(el);
    window.addEventListener('resize', sendHeight);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', sendHeight);
    };
  }, []);

  // Sync saved readings state and save feedback with parent page
  useEffect(() => {
    const onMessage = (event) => {
      if (event.origin !== window.location.origin) return;
      const data = event.data;
      if (!data) return;
      if (data.type === 'pulse-scan:state') {
        setLatestSaved(data.latestSaved || null);
      } else if (data.type === 'pulse-scan:save-result') {
        setSaving(false);
        if (data.ok) {
          setLatestSaved(data.latestSaved || null);
          setManualBpm('');
          setManualRef('');
          setManualError('');
          setShowManualForm(false);
          setSaveNotice('Saved to Pulse History');
          setTimeout(() => setSaveNotice(''), 2600);
        } else {
          setSaveNotice(data.error || 'Could not save reading');
          setTimeout(() => setSaveNotice(''), 3200);
        }
      }
    };
    window.addEventListener('message', onMessage);
    postToParent({ type: 'pulse-scan:request-state' });
    return () => window.removeEventListener('message', onMessage);
  }, []);

  useEffect(() => {
    const worker = new Worker(new URL('./workers/rppg.worker.js', import.meta.url), {
      type: 'module'
    });
    workerRef.current = worker;

    worker.onmessage = (event) => {
      if (event.data?.type !== 'metrics') return;
      const m = event.data.metrics;
      latestBpmRef.current = m.bpm;
      setMetrics(m);
      publishTelemetryToParent(m);

      const now = Date.now();
      if (m.bpm !== null && now - lastLogRef.current >= 1000) {
        if (sessionStartRef.current === null) sessionStartRef.current = now;
        lastLogRef.current = now;
        if (now - lastSessionPushRef.current >= 1000) {
          lastSessionPushRef.current = now;
          postToParent({
            type: 'pulse-scan:session-sample',
            row: {
              timestampMs: now,
              elapsedSec: Math.round((now - sessionStartRef.current) / 100) / 10,
              bpm: m.bpm,
              confidence: m.confidence,
              activeMethod: m.activeMethod,
              hrvRmssdMs: m.hrvRmssdMs
            }
          });
        }
      }
    };

    const runner = neuralRunnerRef.current;
    return () => {
      worker.terminate();
      workerRef.current = null;
      runner.dispose().catch(() => null);
    };
  }, []);

  const handleFrameSample = useCallback((sample) => {
    workerRef.current?.postMessage({ type: 'frame', sample });
  }, []);

  const handleNeuralCrop = useCallback((imageData, timestampMs) => {
    const runner = neuralRunnerRef.current;
    if (!runner.isLoaded()) return;
    runner
      .pushCropImageData(imageData, timestampMs, latestBpmRef.current)
      .then((estimate) => {
        if (estimate) {
          workerRef.current?.postMessage({ type: 'setNeuralEstimate', estimate });
        }
      })
      .catch(() => null);
  }, []);

  const handleModeChange = (mode) => {
    setAlgMode(mode);
    workerRef.current?.postMessage({ type: 'setMode', mode });
  };

  const handleResetSession = useCallback(() => {
    sessionStartRef.current = null;
    lastLogRef.current = 0;
    lastSessionPushRef.current = 0;
    latestBpmRef.current = null;
    neuralRunnerRef.current.reset();
    setMetrics(INITIAL_METRICS);
    publishTelemetryToParent(INITIAL_METRICS);
    postToParent({ type: 'pulse-scan:session-reset' });
    workerRef.current?.postMessage({ type: 'reset' });
  }, []);

  const handleSelectCameraMode = () => {
    if (sourceMode !== 'camera') {
      cameraFeedRef.current?.switchToCamera();
    }
  };

  const handleVideoInputChange = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) {
      cameraFeedRef.current?.loadVideoFile(file);
    }
  };

  const handleSaveReading = () => {
    if (metrics.bpm === null || saving) {
      if (metrics.bpm === null) {
        setSaveNotice('Start a scan and wait about 5s for a reading');
        setTimeout(() => setSaveNotice(''), 2800);
      }
      return;
    }
    setSaving(true);
    postToParent({
      type: 'pulse-scan:save-request',
      bpm: metrics.bpm,
      sqi: metrics.confidence,
      method: metrics.activeMethod ? metrics.activeMethod.toUpperCase() : 'AUTO',
      hrvRmssdMs: metrics.hrvRmssdMs,
      referenceBpm: null,
      isManual: false
    });
  };

  const handleSaveManual = (e) => {
    e.preventDefault();
    const bpmVal = Number(String(manualBpm || '').trim());
    if (!Number.isFinite(bpmVal) || bpmVal < 30 || bpmVal > 240) {
      setManualError('Enter a BPM between 30 and 240.');
      return;
    }
    const refTrim = String(manualRef || '').trim();
    const refVal = refTrim ? Number(refTrim) : null;
    if (refVal !== null && (!Number.isFinite(refVal) || refVal < 30 || refVal > 240)) {
      setManualError('Reference BPM must be between 30 and 240.');
      return;
    }
    setManualError('');
    setSaving(true);
    postToParent({
      type: 'pulse-scan:save-request',
      bpm: Math.round(bpmVal),
      sqi: null,
      method: 'Manual Entry',
      hrvRmssdMs: null,
      referenceBpm: refVal !== null ? Math.round(refVal) : null,
      isManual: true
    });
  };

  const stateBadge = useMemo(() => getSimpleStateLabel(metrics), [metrics]);
  const sqiMeta = useMemo(() => getSignalQualityMeta(metrics.confidence), [metrics.confidence]);
  const beatDuration =
    metrics.bpm && metrics.bpm >= 40 && metrics.bpm <= 210 ? `${(60 / metrics.bpm).toFixed(3)}s` : '1.4s';

  const visibleMethods = neuralStatus.loaded
    ? ['pos', 'chrom', 'omit', 'lgi', 'jade_ica', 'pca', 'green', 'neural']
    : ['pos', 'chrom', 'omit', 'lgi', 'jade_ica', 'pca', 'green'];

  const activeModeLabel =
    algMode === 'auto' ? 'Auto Consensus' : METHOD_SHORT_LABELS[algMode] || algMode.toUpperCase();

  return (
    <div ref={rootRef} className="ps-shell">
      {/* 1. UNIFIED MAIN SCANNER CARD (Header + 2-Column Split Body) */}
      <section className="ps-card overflow-hidden" aria-label="Pulse Scan">
        {/* Single Unified Card Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/70 px-6 py-[18px]">
          <h1 className="text-lg font-bold tracking-tight text-slate-900">Pulse Scan</h1>

          <div className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100/90 p-1">
            <button
              type="button"
              onClick={handleSelectCameraMode}
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                sourceMode === 'camera'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Camera className="h-3.5 w-3.5" />
              Live Camera
            </button>

            <label
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                sourceMode === 'video'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <FileVideo className="h-3.5 w-3.5" />
              {videoFileName ? 'Replace Video' : 'Analyze Video'}
              <input type="file" accept="video/*" onChange={handleVideoInputChange} className="hidden" />
            </label>
          </div>
        </div>

        {/* 2-Column Split Body: Left natural-ratio video (~54%) | Right 2x2 metrics + Save bar (~46%) */}
        <div className="grid grid-cols-1 items-stretch gap-4 px-6 pb-6 pt-4 lg:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)]">
          {/* Left Column: Natural Aspect Ratio Video Feed + Control Bar */}
          <CameraFeed
            ref={cameraFeedRef}
            sourceMode={sourceMode}
            onSourceModeChange={setSourceMode}
            videoFileName={videoFileName}
            onVideoFileNameChange={setVideoFileName}
            onFrameSample={handleFrameSample}
            onNeuralCrop={handleNeuralCrop}
            neuralStatus={neuralStatus}
            onResetSession={handleResetSession}
            trackingState={metrics.trackingState}
            bufferProgress={metrics.bufferProgress}
          />

          {/* Right Column: 2x2 Live Metrics Grid + Compact Save Action Row */}
          <div className="flex flex-col justify-between gap-3">
            <div className="grid flex-1 grid-cols-2 grid-rows-2 gap-3" aria-label="Live Pulse Metrics">
              {/* Metric 1: Live Heart Rate */}
              <div className="ps-well flex flex-col justify-center gap-2 p-4">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Live Heart Rate
                  </span>
                  <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold ${stateBadge.cls}`}>
                    {stateBadge.label}
                  </span>
                </div>
                <div className="flex items-center gap-2.5">
                  <div
                    style={{ animationDuration: beatDuration }}
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border ${
                      metrics.bpm === null
                        ? 'border-slate-200 bg-white text-slate-400'
                        : 'animate-cardiac-beat border-red-200 bg-red-50 text-[#DC2626]'
                    }`}
                  >
                    <Heart className="h-5 w-5 fill-current" />
                  </div>
                  <div className="flex items-baseline gap-1">
                    <span className="ps-bpm-display text-3xl font-bold leading-none tracking-tight sm:text-4xl">
                      {metrics.bpm ?? '--'}
                    </span>
                    <span className="text-xs font-semibold uppercase text-slate-500">BPM</span>
                  </div>
                </div>
              </div>

              {/* Metric 2: Signal Quality */}
              <div className="ps-well flex flex-col justify-center gap-2.5 p-4">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Signal Quality
                  </span>
                  <span className={`text-xs font-semibold tabular-nums ${sqiMeta.textCls}`}>
                    {sqiMeta.label} ({metrics.confidence}%)
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200/85">
                  <div
                    style={{ width: `${metrics.confidence}%` }}
                    className={`h-full rounded-full transition-all duration-300 ${sqiMeta.barCls}`}
                  />
                </div>
                {metrics.bufferProgress > 0 && metrics.bufferProgress < 1 ? (
                  <span className="text-[11px] text-slate-500 tabular-nums">
                    Warming up… {Math.round(metrics.bufferProgress * 100)}%
                  </span>
                ) : (
                  <span className="text-[11px] text-slate-500">Hold still for best clarity</span>
                )}
              </div>

              {/* Metric 3: Session Avg */}
              <div className="ps-well flex flex-col justify-center gap-1.5 p-4">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  <BarChart3 className="h-3.5 w-3.5 text-blue-600" />
                  Session Avg
                </div>
                <p className="text-2xl font-bold leading-tight text-slate-900 tabular-nums sm:text-3xl">
                  {metrics.sessionMeanBpm === null ? '--' : `${metrics.sessionMeanBpm} BPM`}
                </p>
                <p className="text-[11px] text-slate-500 tabular-nums">
                  Min {metrics.sessionMinBpm ?? '--'} · Max {metrics.sessionMaxBpm ?? '--'}
                </p>
              </div>

              {/* Metric 4: HRV (Stress & Recovery) */}
              <div className="ps-well flex flex-col justify-center gap-1.5 p-4">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  <Activity className="h-3.5 w-3.5 text-emerald-600" />
                  HRV (Stress &amp; Recovery)
                </div>
                <p className="text-2xl font-bold leading-tight text-slate-900 tabular-nums sm:text-3xl">
                  {metrics.hrvRmssdMs === null ? '--' : `${metrics.hrvRmssdMs} ms`}
                </p>
                <p className="text-[11px] text-slate-500">
                  {metrics.hrvRmssdMs === null ? 'Refines over 30–60s' : 'Higher reflects calm recovery'}
                </p>
              </div>
            </div>

            {/* Compact Action Row aligned neatly at bottom of right column */}
            <div className="ps-well px-3.5 py-2.5" aria-label="Save Reading Actions">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSaveReading}
                    disabled={saving || metrics.bpm === null}
                    className="ps-btn-primary inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold"
                  >
                    <Save className="h-3.5 w-3.5" />
                    {saving ? 'Saving…' : metrics.bpm !== null ? `Save Reading (${metrics.bpm} BPM)` : 'Save Reading'}
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setShowManualForm((v) => !v);
                      setManualError('');
                    }}
                    className="ps-btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add Manually
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  {saveNotice && (
                    <span className="font-semibold text-emerald-700">{saveNotice}</span>
                  )}
                  <span className="font-medium text-slate-600 tabular-nums">
                    {latestSaved?.bpm ? `Latest saved: ${latestSaved.bpm} BPM` : 'No saved readings yet'}
                  </span>
                </div>
              </div>

              {showManualForm && (
                <form
                  onSubmit={handleSaveManual}
                  className="mt-2.5 flex flex-wrap items-end gap-3 border-t border-slate-200/80 pt-2.5"
                >
                  <div className="flex flex-col gap-1">
                    <label htmlFor="ps-manual-bpm" className="text-[11px] font-semibold text-slate-600">
                      Heart Rate (BPM) *
                    </label>
                    <input
                      id="ps-manual-bpm"
                      type="number"
                      min="30"
                      max="240"
                      required
                      value={manualBpm}
                      onChange={(e) => setManualBpm(e.target.value)}
                      placeholder="e.g. 72"
                      className="ps-input w-28 px-2.5 py-1.5 text-xs tabular-nums"
                    />
                  </div>

                  <div className="flex flex-col gap-1">
                    <label htmlFor="ps-manual-ref" className="text-[11px] font-semibold text-slate-600">
                      Oximeter Ref
                    </label>
                    <input
                      id="ps-manual-ref"
                      type="number"
                      min="30"
                      max="240"
                      value={manualRef}
                      onChange={(e) => setManualRef(e.target.value)}
                      placeholder="Optional"
                      className="ps-input w-28 px-2.5 py-1.5 text-xs tabular-nums"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={saving}
                    className="ps-btn-primary px-3.5 py-1.5 text-xs font-semibold"
                  >
                    {saving ? 'Saving…' : 'Save'}
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setShowManualForm(false);
                      setManualError('');
                    }}
                    className="ps-btn-secondary px-3 py-1.5 text-xs font-semibold"
                  >
                    Cancel
                  </button>

                  {manualError && (
                    <span className="w-full text-[11px] font-medium text-rose-600">{manualError}</span>
                  )}
                </form>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 2. LIVE PULSE WAVE (Liquid Glass + Cardiac Red Heart Wave) */}
      <WaveformChart waveform={metrics.waveform} locked={metrics.trackingState === 'locked'} />

      {/* 3. COMPACT COLLAPSIBLE rPPG SIGNAL ENGINE */}
      <section className="ps-card px-4 py-3" aria-label="rPPG Signal Engine">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-900">rPPG Signal Engine</h2>
            <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
              {activeModeLabel}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="ps-alg-select" className="sr-only">
              Select rPPG algorithm
            </label>
            <select
              id="ps-alg-select"
              value={algMode}
              onChange={(e) => handleModeChange(e.target.value)}
              className="ps-select px-3 py-1.5 text-xs font-medium"
            >
              {ALGORITHMS.filter((a) => a.id !== 'neural' || neuralStatus.loaded).map((alg) => (
                <option key={alg.id} value={alg.id}>
                  {alg.label}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setEngineExpanded((v) => !v)}
              aria-expanded={engineExpanded}
              className="ps-btn-secondary inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold"
            >
              <span>{engineExpanded ? 'Hide' : 'Details'}</span>
              {engineExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          </div>
        </div>

        {engineExpanded && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-200/80 pt-3">
            {visibleMethods.map((key) => {
              const est = metrics.methodEstimates[key] || { bpm: null, sqi: 0 };
              const isActive = metrics.activeMethod === key;
              return (
                <span
                  key={key}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs tabular-nums ${
                    isActive
                      ? 'border-blue-300 bg-blue-50 font-semibold text-blue-800'
                      : 'border-slate-200 bg-slate-50 text-slate-700'
                  }`}
                >
                  <span className="font-semibold">{METHOD_SHORT_LABELS[key] || key.toUpperCase()}:</span>
                  <span>{est.bpm === null ? '--' : est.bpm}</span>
                </span>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
