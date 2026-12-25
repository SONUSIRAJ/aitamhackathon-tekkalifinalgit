import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { FilesetResolver, FaceLandmarker } from '@mediapipe/tasks-vision';
import {
  Camera,
  Loader2,
  Lock,
  Pause,
  Play,
  RefreshCw,
  Unlock
} from 'lucide-react';
import { computeFaceRoiBounds, extractRoisFromLandmarks } from '../../../roiExtractor.js';
import {
  analyzeFrameSignal,
  isInfraredCameraLabel,
  isRearCameraLabel,
  isVirtualCameraLabel,
  pickPreferredPhysicalCamera,
  shouldMirrorCameraTrack
} from '../../../cameraSelect.js';

const ROI_COLORS = {
  forehead: '#34d399',
  leftCheek: '#38bdf8',
  rightCheek: '#a78bfa'
};

const METADATA_TIMEOUT_MS = 6000;
const ASSET_IDLE_TIMEOUT_MS = 25000;

// Module-level serialized cache/queue so overlapping mounts (React StrictMode,
// Retry clicks, GPU->CPU fallback) NEVER collide on MediaPipe's global ModuleFactory
// or re-download the 3.7 MB face_landmarker.task model multiple times.
let cachedModelBytes = null;
let modelDownloadPromise = null;
let initQueue = Promise.resolve();

async function fetchBinaryWithIdleTimeout(url, idleMs = ASSET_IDLE_TIMEOUT_MS) {
  const controller = typeof AbortController === 'function' ? new AbortController() : null;
  let idleTimer = null;
  const resetTimer = () => {
    if (idleTimer !== null) window.clearTimeout(idleTimer);
    if (controller) {
      idleTimer = window.setTimeout(() => controller.abort(), idleMs);
    }
  };

  resetTimer();
  try {
    const res = await fetch(url, {
      cache: 'force-cache',
      signal: controller?.signal
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status} loading ${url.split('/').pop()}`);
    }
    if (!res.body || typeof res.body.getReader !== 'function') {
      const buf = await res.arrayBuffer();
      return new Uint8Array(buf);
    }

    const reader = res.body.getReader();
    const chunks = [];
    let total = 0;
    while (true) {
      resetTimer();
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        chunks.push(value);
        total += value.byteLength;
      }
    }

    const merged = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return merged;
  } finally {
    if (idleTimer !== null) window.clearTimeout(idleTimer);
  }
}

async function getFaceLandmarkerModelBytes(modelUrl) {
  if (cachedModelBytes && cachedModelBytes.byteLength > 0) {
    return cachedModelBytes;
  }
  if (modelDownloadPromise) {
    return modelDownloadPromise;
  }

  modelDownloadPromise = (async () => {
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      try {
        const bytes = await fetchBinaryWithIdleTimeout(modelUrl);
        if (!bytes || bytes.byteLength < 100000) {
          throw new Error('Model file appears incomplete or empty.');
        }
        cachedModelBytes = bytes;
        return bytes;
      } catch (err) {
        lastErr = err;
        if (attempt < 2) {
          await new Promise((r) => window.setTimeout(r, 900));
        }
      }
    }
    throw lastErr || new Error('Unable to download face_landmarker.task');
  })().finally(() => {
    modelDownloadPromise = null;
  });

  return modelDownloadPromise;
}

function getMediaPipeAssetUrls() {
  const baseHref = typeof window !== 'undefined' ? window.location.href : '';
  const wasmUrl = new URL('./wasm-1.4.0', baseHref).href;
  const modelUrl = new URL('./models/face_landmarker.task', baseHref).href;
  return { wasmUrl, modelUrl };
}

function waitForVideoMetadata(video, timeoutMs = METADATA_TIMEOUT_MS) {
  if (!video) return Promise.resolve(false);
  if (video.readyState >= 1) return Promise.resolve(true);

  return new Promise((resolve, reject) => {
    let settled = false;
    let timerId = null;

    const cleanup = () => {
      if (timerId !== null) {
        window.clearTimeout(timerId);
        timerId = null;
      }
      video.removeEventListener('loadedmetadata', onReady);
      video.removeEventListener('loadeddata', onReady);
      video.removeEventListener('error', onError);
    };

    const onReady = () => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(true);
    };

    const onError = () => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(new Error('Video stream failed to load metadata.'));
    };

    timerId = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      cleanup();
      // Proceed if frames became ready silently; otherwise report failure gracefully
      if (video.readyState >= 1 || (video.videoWidth > 0 && video.videoHeight > 0)) {
        resolve(true);
      } else {
        reject(new Error('Camera stream did not deliver video frames in time.'));
      }
    }, timeoutMs);

    video.addEventListener('loadedmetadata', onReady, { once: true });
    video.addEventListener('loadeddata', onReady, { once: true });
    video.addEventListener('error', onError, { once: true });
  });
}

function formatCameraError(err) {
  const name = err?.name || '';
  const msg = err?.message || '';
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'Camera permission was denied. Allow camera access in your browser settings and click Start Scan again.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No camera was found on this device. Connect a webcam or switch to Analyze Video.';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'Camera is currently in use by another app or tab. Close it and click Start Scan again.';
  }
  if (name === 'OverconstrainedError' || name === 'ConstraintNotSatisfiedError') {
    return 'Selected camera settings are unsupported. Click Start Scan again to use the default camera.';
  }
  if (name === 'AbortError') {
    return 'Camera startup was interrupted. Click Start Scan to retry.';
  }
  if (name === 'SecurityError') {
    return 'Camera access is blocked by browser security. Open this app over HTTPS or localhost.';
  }
  return msg ? `Unable to start camera: ${msg}` : 'Unable to access camera. Check permissions and try again.';
}

async function runFaceLandmarkerCreate(preferCpu = false) {
  const { wasmUrl, modelUrl } = getMediaPipeAssetUrls();

  // Pre-fetch the model once into memory so GPU->CPU fallback and retries
  // never trigger duplicate downloads or fail mid-transfer.
  const modelBytes = await getFaceLandmarkerModelBytes(modelUrl);

  const vision = await FilesetResolver.forVisionTasks(wasmUrl);
  // Explicitly disable experimental crossOriginStorage so standard HTTP caching works everywhere.
  vision.crossOriginStorage = false;

  const baseOptions = {
    runningMode: 'VIDEO',
    numFaces: 1,
    minFaceDetectionConfidence: 0.5,
    minFacePresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
    outputFaceBlendshapes: false,
    outputFacialTransformationMatrixes: false
  };

  if (!preferCpu) {
    try {
      // Wait for GPU creation to settle naturally before any CPU fallback —
      // never race it with a short timeout, because overlapping calls clobber
      // MediaPipe's global self.ModuleFactory.
      const landmarker = await FaceLandmarker.createFromOptions(vision, {
        ...baseOptions,
        baseOptions: {
          modelAssetBuffer: modelBytes.slice(),
          delegate: 'GPU'
        }
      });
      return { landmarker, delegate: 'GPU' };
    } catch (gpuErr) {
      console.warn('Pulse Scan: GPU FaceLandmarker unavailable, falling back to CPU:', gpuErr?.message || gpuErr);
    }
  }

  const landmarker = await FaceLandmarker.createFromOptions(vision, {
    ...baseOptions,
    baseOptions: {
      modelAssetBuffer: modelBytes.slice(),
      delegate: 'CPU'
    }
  });
  return { landmarker, delegate: 'CPU' };
}

function createFaceLandmarker(preferCpu = false) {
  // Strictly serialize MediaPipe initialization calls across mounts/retries.
  const run = async () => {
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      try {
        return await runFaceLandmarkerCreate(preferCpu || attempt > 1);
      } catch (err) {
        lastErr = err;
        console.warn(`Pulse Scan: FaceLandmarker init attempt ${attempt} failed:`, err?.message || err);
        if (attempt < 2) {
          await new Promise((r) => window.setTimeout(r, 1000));
        }
      }
    }
    throw lastErr || new Error('Face tracker failed to initialize.');
  };

  const task = initQueue.then(run, run);
  initQueue = task.then(
    () => undefined,
    () => undefined
  );
  return task;
}

function makeWorkCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

const SMOOTH_CHECK_INDICES = [10, 151, 117, 346, 33, 263, 1];

/**
 * Speed-adaptive exponential smoother over MediaPipe normalized landmarks.
 * Eliminates +/-1.5px frame-to-frame polygon edge jitter while sitting still
 * without lagging behind intentional head motion.
 */
function smoothLandmarks(raw, prev) {
  if (!prev || prev.length !== raw.length) {
    return raw.map((lm) => ({ x: lm.x, y: lm.y, z: lm.z || 0 }));
  }
  let dispSum = 0;
  let dispCount = 0;
  for (const idx of SMOOTH_CHECK_INDICES) {
    const r = raw[idx];
    const p = prev[idx];
    if (r && p) {
      dispSum += Math.hypot(r.x - p.x, r.y - p.y);
      dispCount += 1;
    }
  }
  const meanDisp = dispCount > 0 ? dispSum / dispCount : 0;
  const alpha = meanDisp < 0.004 ? 0.22 : meanDisp < 0.015 ? 0.5 : 0.85;
  const inv = 1 - alpha;
  for (let i = 0; i < raw.length; i += 1) {
    const r = raw[i];
    const p = prev[i];
    p.x = inv * p.x + alpha * r.x;
    p.y = inv * p.y + alpha * r.y;
    p.z = inv * p.z + alpha * (r.z || 0);
  }
  return prev;
}

function stopMediaStream(stream) {
  if (!stream) return;
  for (const track of stream.getTracks()) {
    try {
      track.stop();
    } catch {
      // Ignore track stop errors
    }
  }
}

const CameraFeed = forwardRef(function CameraFeed(
  {
    sourceMode,
    onSourceModeChange,
    videoFileName,
    onVideoFileNameChange,
    onFrameSample,
    onNeuralCrop,
    neuralStatus,
    onResetSession,
    trackingState,
    bufferProgress
  },
  ref
) {
  const videoRef = useRef(null);
  const overlayCanvasRef = useRef(null);
  const detectCanvasRef = useRef(null);
  const roiCanvasRef = useRef(null);
  const cropCanvasRef = useRef(null);
  const landmarkerRef = useRef(null);
  const streamRef = useRef(null);
  const trackReaderRef = useRef(null);
  const videoUrlRef = useRef(null);
  const prevCentroidRef = useRef(null);
  const smoothedLandmarksRef = useRef(null);
  const lastDetectTsRef = useRef(-1);
  const lastSampleTsRef = useRef(-1);
  const loopTokenRef = useRef(0);
  const mountedRef = useRef(true);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [facingMode, setFacingMode] = useState('user');
  const [isTrackMirrored, setIsTrackMirrored] = useState(true);
  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [modelState, setModelState] = useState('loading');
  const [modelError, setModelError] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);
  const [aeLocked, setAeLocked] = useState(false);
  const [aeSupported, setAeSupported] = useState(false);
  const [aspectRatio, setAspectRatio] = useState('4 / 3');
  const [placeholderNotice, setPlaceholderNotice] = useState(null);

  const sourceModeRef = useRef(sourceMode);
  const facingModeRef = useRef(facingMode);
  const selectedDeviceIdRef = useRef(selectedDeviceId);
  const devicesRef = useRef(devices);
  const activeTrackLabelRef = useRef('');
  const prevDiagSampleRef = useRef(null);
  const lastDiagCheckTsRef = useRef(-1);
  const staticFrameStreakRef = useRef(0);
  const cpuFallbackAttemptedRef = useRef(false);
  const neuralLoadedRef = useRef(Boolean(neuralStatus?.loaded));
  const neuralDimsRef = useRef({ w: neuralStatus?.width || 72, h: neuralStatus?.height || 72 });
  const initTokenRef = useRef(0);

  useEffect(() => {
    sourceModeRef.current = sourceMode;
  }, [sourceMode]);

  useEffect(() => {
    facingModeRef.current = facingMode;
  }, [facingMode]);

  useEffect(() => {
    selectedDeviceIdRef.current = selectedDeviceId;
  }, [selectedDeviceId]);

  useEffect(() => {
    devicesRef.current = devices;
  }, [devices]);

  useEffect(() => {
    neuralLoadedRef.current = Boolean(neuralStatus?.loaded);
    neuralDimsRef.current = {
      w: neuralStatus?.width || 72,
      h: neuralStatus?.height || 72
    };
  }, [neuralStatus]);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = list.filter((d) => d.kind === 'videoinput');
      if (!mountedRef.current) return videoInputs;
      devicesRef.current = videoInputs;
      setDevices(videoInputs);
      if (videoInputs.length > 0 && !selectedDeviceIdRef.current) {
        const preferred = pickPreferredPhysicalCamera(videoInputs, facingModeRef.current);
        if (preferred?.deviceId) {
          selectedDeviceIdRef.current = preferred.deviceId;
          setSelectedDeviceId(preferred.deviceId);
        }
      }
      return videoInputs;
    } catch {
      return [];
    }
  }, []);

  const clearOverlay = useCallback(() => {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (ctx) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }, []);

  const stopStream = useCallback(() => {
    loopTokenRef.current += 1;
    prevCentroidRef.current = null;
    smoothedLandmarksRef.current = null;
    lastSampleTsRef.current = -1;
    prevDiagSampleRef.current = null;
    lastDiagCheckTsRef.current = -1;
    staticFrameStreakRef.current = 0;
    activeTrackLabelRef.current = '';
    setPlaceholderNotice(null);
    setIsStarting(false);

    if (trackReaderRef.current) {
      const reader = trackReaderRef.current;
      trackReaderRef.current = null;
      reader.cancel().catch(() => null);
    }

    if (streamRef.current) {
      stopMediaStream(streamRef.current);
      streamRef.current = null;
    }

    const video = videoRef.current;
    if (video) {
      try {
        video.pause();
      } catch {
        // Ignore pause errors
      }
      video.srcObject = null;
      if (sourceModeRef.current === 'camera') {
        video.removeAttribute('src');
      }
    }
    clearOverlay();
    setIsStreaming(false);
    setIsTrackMirrored(facingModeRef.current === 'user');
    setAeLocked(false);
    setAeSupported(false);
  }, [clearOverlay]);

  const initFaceLandmarker = useCallback((preferCpu = false) => {
    const token = ++initTokenRef.current;
    setModelState('loading');
    setModelError(null);

    createFaceLandmarker(preferCpu)
      .then((res) => {
        if (!mountedRef.current || token !== initTokenRef.current) {
          try {
            res.landmarker.close();
          } catch {
            // Ignore close errors
          }
          return;
        }
        const prev = landmarkerRef.current;
        landmarkerRef.current = res;
        if (prev?.landmarker) {
          try {
            prev.landmarker.close();
          } catch {
            // Ignore close errors
          }
        }
        setModelState('ready');
        setModelError(null);
      })
      .catch((err) => {
        if (!mountedRef.current || token !== initTokenRef.current) return;
        setModelState('error');
        setModelError(
          err instanceof Error
            ? `Face tracker failed to load: ${err.message}. Check your connection and retry.`
            : 'Face tracker model failed to load. Click Retry to try again.'
        );
      });
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    initFaceLandmarker(false);
    void refreshDevices();
    navigator.mediaDevices?.addEventListener?.('devicechange', refreshDevices);

    return () => {
      mountedRef.current = false;
      initTokenRef.current += 1;
      loopTokenRef.current += 1;
      navigator.mediaDevices?.removeEventListener?.('devicechange', refreshDevices);
      if (trackReaderRef.current) {
        trackReaderRef.current.cancel().catch(() => null);
        trackReaderRef.current = null;
      }
      if (streamRef.current) {
        stopMediaStream(streamRef.current);
        streamRef.current = null;
      }
      if (landmarkerRef.current?.landmarker) {
        try {
          landmarkerRef.current.landmarker.close();
        } catch {
          // Ignore close errors
        }
        landmarkerRef.current = null;
      }
      if (videoUrlRef.current) {
        URL.revokeObjectURL(videoUrlRef.current);
        videoUrlRef.current = null;
      }
    };
  }, [initFaceLandmarker, refreshDevices]);

  const drawOverlay = useCallback((width, height, polygons, mirrored) => {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.clearRect(0, 0, width, height);
    if (!polygons) {
      ctx.save();
      ctx.strokeStyle = 'rgba(226, 232, 240, 0.50)';
      ctx.lineWidth = 2;
      ctx.setLineDash([8, 6]);
      ctx.beginPath();
      ctx.ellipse(width / 2, height * 0.48, width * 0.22, height * 0.34, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
      return;
    }

    for (const name of ['forehead', 'leftCheek', 'rightCheek']) {
      const poly = polygons[name];
      if (!poly || poly.length < 3) continue;
      ctx.save();
      ctx.beginPath();
      for (let i = 0; i < poly.length; i += 1) {
        const x = mirrored ? width - poly[i].x : poly[i].x;
        const y = poly[i].y;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.strokeStyle = ROI_COLORS[name];
      ctx.lineWidth = 2;
      ctx.fillStyle =
        name === 'forehead'
          ? 'rgba(52, 211, 153, 0.14)'
          : name === 'leftCheek'
            ? 'rgba(56, 189, 248, 0.14)'
            : 'rgba(167, 139, 250, 0.14)';
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }, []);

  /**
   * Shared per-frame processor: detects landmarks on <=480px detectCanvas,
   * samples full-resolution (<=640px) ROI pixels via tight face-bbox getImageData (stride=1).
   */
  const processImageSource = useCallback(
    (source, srcW, srcH, rawTimestampMs, mirrored) => {
      if (!srcW || !srcH) return;

      setAspectRatio((prev) => {
        const next = `${srcW} / ${srcH}`;
        return prev === next ? prev : next;
      });

      const rScale = srcW > 640 ? 640 / srcW : 1;
      const rw = Math.max(160, Math.round(srcW * rScale));
      const rh = Math.max(120, Math.round(srcH * rScale));

      const model = landmarkerRef.current;
      if (!model) {
        // Keep the camera preview alive and guide overlay centered while face model loads
        drawOverlay(rw, rh, null, mirrored);
        return;
      }

      const timestampMs =
        lastSampleTsRef.current >= 0 && rawTimestampMs <= lastSampleTsRef.current
          ? lastSampleTsRef.current + 1
          : rawTimestampMs;
      lastSampleTsRef.current = timestampMs;

      const dScale = srcW > 480 ? 480 / srcW : 1;
      const dw = Math.max(160, Math.round(srcW * dScale));
      const dh = Math.max(120, Math.round(srcH * dScale));

      if (!detectCanvasRef.current) {
        detectCanvasRef.current = makeWorkCanvas(dw, dh);
      }
      const detectCanvas = detectCanvasRef.current;
      if (detectCanvas.width !== dw || detectCanvas.height !== dh) {
        detectCanvas.width = dw;
        detectCanvas.height = dh;
      }
      const dCtx = detectCanvas.getContext('2d', { willReadFrequently: true });
      if (!dCtx) return;
      dCtx.drawImage(source, 0, 0, dw, dh);

      const detectTs = Math.max(Math.floor(timestampMs), lastDetectTsRef.current + 1);
      lastDetectTsRef.current = detectTs;

      let rawLandmarks = null;
      try {
        rawLandmarks = model.landmarker.detectForVideo(detectCanvas, detectTs).faceLandmarks?.[0] || null;
      } catch {
        if (model.delegate === 'GPU' && !cpuFallbackAttemptedRef.current) {
          cpuFallbackAttemptedRef.current = true;
          createFaceLandmarker(true)
            .then((cpuRes) => {
              if (!mountedRef.current) {
                cpuRes.landmarker.close();
                return;
              }
              const prev = landmarkerRef.current;
              landmarkerRef.current = cpuRes;
              setModelState('ready');
              prev?.landmarker?.close?.();
            })
            .catch(() => null);
        }
        return;
      }

      if (!rawLandmarks || rawLandmarks.length < 468) {
        prevCentroidRef.current = null;
        smoothedLandmarksRef.current = null;
        drawOverlay(rw, rh, null, mirrored);

        if (sourceModeRef.current === 'camera' && timestampMs - lastDiagCheckTsRef.current >= 400) {
          lastDiagCheckTsRef.current = timestampMs;
          const diag = analyzeFrameSignal(dCtx.getImageData(0, 0, dw, dh), prevDiagSampleRef.current);
          prevDiagSampleRef.current = diag.samples;
          if (diag.isStaticPlaceholder) {
            staticFrameStreakRef.current += 1;
            if (staticFrameStreakRef.current >= 5) {
              const activeLabel = activeTrackLabelRef.current;
              const currentId = selectedDeviceIdRef.current;
              const altDevice =
                pickPreferredPhysicalCamera(
                  devicesRef.current.filter((d) => d.deviceId !== currentId),
                  facingModeRef.current
                ) ||
                devicesRef.current.find((d) => d.deviceId && d.deviceId !== currentId && !isVirtualCameraLabel(d.label)) ||
                null;
              const isVirtual = isVirtualCameraLabel(activeLabel);
              const reasonText = diag.isCoveredDark
                ? `Camera "${activeLabel || 'Active camera'}" appears dark or covered (no face visible).`
                : isVirtual
                  ? `Virtual camera "${activeLabel || 'Camo'}" is showing a disconnected grey placeholder instead of live video.`
                  : `Camera "${activeLabel || 'Active camera'}" is outputting a static grey placeholder with no visible face.`;
              setPlaceholderNotice({
                message: altDevice
                  ? `${reasonText} Switch to your physical camera (${altDevice.label || 'Webcam'}).`
                  : `${reasonText} Choose another camera below or uncover your webcam.`,
                altDevice
              });
            }
          } else {
            staticFrameStreakRef.current = 0;
            setPlaceholderNotice((prev) => (prev ? null : prev));
          }
        }

        onFrameSample({
          timestampMs,
          forehead: null,
          leftCheek: null,
          rightCheek: null,
          motionScore: 0,
          faceDetected: false,
          rescanJump: false
        });
        return;
      }

      const landmarks = smoothLandmarks(rawLandmarks, smoothedLandmarksRef.current);
      smoothedLandmarksRef.current = landmarks;

      if (staticFrameStreakRef.current > 0) {
        staticFrameStreakRef.current = 0;
        setPlaceholderNotice(null);
      }

      if (!roiCanvasRef.current) {
        roiCanvasRef.current = makeWorkCanvas(rw, rh);
      }
      const roiCanvas = roiCanvasRef.current;
      if (roiCanvas.width !== rw || roiCanvas.height !== rh) {
        roiCanvas.width = rw;
        roiCanvas.height = rh;
      }
      const rCtx = roiCanvas.getContext('2d', { willReadFrequently: true });
      if (!rCtx) return;
      rCtx.drawImage(source, 0, 0, rw, rh);

      // Read back only the tight face bounding box around forehead + cheeks (5-8x less bandwidth)
      const bounds = computeFaceRoiBounds(landmarks, rw, rh, 12);
      const faceImageData = rCtx.getImageData(bounds.x, bounds.y, bounds.width, bounds.height);

      const roiData = extractRoisFromLandmarks(landmarks, faceImageData, prevCentroidRef.current, {
        x: bounds.x,
        y: bounds.y,
        fullWidth: rw,
        fullHeight: rh
      });

      const rescanJump = !prevCentroidRef.current;
      prevCentroidRef.current = roiData.centroid;
      drawOverlay(rw, rh, roiData.polygons, mirrored);

      onFrameSample({
        timestampMs,
        forehead: roiData.samples.forehead,
        leftCheek: roiData.samples.leftCheek,
        rightCheek: roiData.samples.rightCheek,
        motionScore: roiData.motionScore,
        faceDetected: true,
        rescanJump
      });

      if (neuralLoadedRef.current && onNeuralCrop) {
        const { w: cw, h: ch } = neuralDimsRef.current;
        if (!cropCanvasRef.current) {
          cropCanvasRef.current = makeWorkCanvas(cw, ch);
        }
        const cropCanvas = cropCanvasRef.current;
        if (cropCanvas.width !== cw || cropCanvas.height !== ch) {
          cropCanvas.width = cw;
          cropCanvas.height = ch;
        }
        const cCtx = cropCanvas.getContext('2d', { willReadFrequently: true });
        if (cCtx) {
          cCtx.drawImage(roiCanvas, bounds.x, bounds.y, bounds.width, bounds.height, 0, 0, cw, ch);
          onNeuralCrop(cCtx.getImageData(0, 0, cw, ch), timestampMs);
        }
      }
    },
    [drawOverlay, onFrameSample, onNeuralCrop]
  );

  const startProcessingLoop = useCallback(
    (mirrored, activeMode = sourceModeRef.current, track = null) => {
      const token = ++loopTokenRef.current;
      const video = videoRef.current;
      if (!video) return;

      let lastRawMediaMs = 0;
      let loopOffsetMs = 0;

      const computeVideoTs = (now, mediaSec) => {
        if (activeMode !== 'video' || !mediaSec || mediaSec <= 0) return now;
        const rawMs = mediaSec * 1000;
        if (rawMs < lastRawMediaMs - 400) {
          // Video looped back to 0: keep timestamps strictly monotonic
          loopOffsetMs += lastRawMediaMs + 33.33;
        }
        lastRawMediaMs = rawMs;
        return loopOffsetMs + rawMs;
      };

      const startVideoElementLoop = () => {
        if (token !== loopTokenRef.current) return;
        const vid = videoRef.current;
        if (!vid) return;

        if (typeof vid.requestVideoFrameCallback === 'function') {
          const onVideoFrame = (now, meta) => {
            if (token !== loopTokenRef.current) return;
            const currentVid = videoRef.current;
            if (currentVid && !currentVid.paused && !currentVid.ended && currentVid.readyState >= 2) {
              const ts = computeVideoTs(now, meta?.mediaTime);
              processImageSource(currentVid, currentVid.videoWidth || 640, currentVid.videoHeight || 480, ts, mirrored);
            }
            currentVid?.requestVideoFrameCallback(onVideoFrame);
          };
          vid.requestVideoFrameCallback(onVideoFrame);
        } else {
          const onRaf = (now) => {
            if (token !== loopTokenRef.current) return;
            const currentVid = videoRef.current;
            if (currentVid && !currentVid.paused && !currentVid.ended && currentVid.readyState >= 2) {
              const ts = computeVideoTs(now, currentVid.currentTime);
              processImageSource(
                currentVid,
                currentVid.videoWidth || 640,
                currentVid.videoHeight || 480,
                ts,
                mirrored
              );
            }
            requestAnimationFrame(onRaf);
          };
          requestAnimationFrame(onRaf);
        }
      };

      if (typeof video.requestVideoFrameCallback === 'function' || activeMode === 'video' || !track) {
        startVideoElementLoop();
        return;
      }

      if (
        activeMode === 'camera' &&
        track &&
        typeof window !== 'undefined' &&
        typeof window.MediaStreamTrackProcessor === 'function'
      ) {
        try {
          const processor = new window.MediaStreamTrackProcessor({ track });
          const reader = processor.readable.getReader();
          trackReaderRef.current = reader;

          let baseFrameTsUs = null;
          let basePerfMs = null;

          (async () => {
            while (token === loopTokenRef.current) {
              const { value: frame, done } = await reader.read();
              if (done || !frame) break;
              try {
                if (token !== loopTokenRef.current) break;
                const vw = frame.displayWidth || frame.codedWidth || video.videoWidth || 640;
                const vh = frame.displayHeight || frame.codedHeight || video.videoHeight || 480;
                let tsMs;
                if (typeof frame.timestamp === 'number' && Number.isFinite(frame.timestamp)) {
                  if (baseFrameTsUs === null) {
                    baseFrameTsUs = frame.timestamp;
                    basePerfMs = performance.now();
                  }
                  tsMs = basePerfMs + (frame.timestamp - baseFrameTsUs) / 1000;
                } else {
                  tsMs = performance.now();
                }
                processImageSource(frame, vw, vh, tsMs, mirrored);
              } finally {
                frame.close();
              }
            }
          })().catch(() => {
            if (token === loopTokenRef.current) {
              trackReaderRef.current = null;
              startVideoElementLoop();
            }
          });
          return;
        } catch {
          // Fall through to VideoFrameCB / RAF below
        }
      }

      startVideoElementLoop();
    },
    [processImageSource]
  );

  const openCameraStream = useCallback(async (mode, targetDeviceId) => {
    const cleanDeviceId = typeof targetDeviceId === 'string' ? targetDeviceId.trim() : '';
    const baseConstraints = {
      video: cleanDeviceId
        ? {
            deviceId: { exact: cleanDeviceId },
            width: { ideal: 640 },
            height: { ideal: 480 }
          }
        : {
            facingMode: mode || 'user',
            width: { ideal: 640 },
            height: { ideal: 480 }
          },
      audio: false
    };

    try {
      return await navigator.mediaDevices.getUserMedia(baseConstraints);
    } catch (firstErr) {
      if (firstErr?.name === 'NotAllowedError' || firstErr?.name === 'PermissionDeniedError') {
        throw firstErr;
      }

      if (cleanDeviceId) {
        selectedDeviceIdRef.current = '';
        setSelectedDeviceId('');
        try {
          return await navigator.mediaDevices.getUserMedia({
            video: {
              facingMode: mode || 'user',
              width: { ideal: 640 },
              height: { ideal: 480 }
            },
            audio: false
          });
        } catch (secondErr) {
          if (secondErr?.name === 'NotAllowedError' || secondErr?.name === 'PermissionDeniedError') {
            throw secondErr;
          }
        }
      }

      // Final clean fallback for cameras that reject ideal dimensions/facingMode
      return navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    }
  }, []);

  const attachAndPlayStream = useCallback(async (video, stream) => {
    video.playsInline = true;
    video.muted = true;
    video.srcObject = stream;

    await waitForVideoMetadata(video);

    if (video.videoWidth > 0 && video.videoHeight > 0) {
      const nextRatio = `${video.videoWidth} / ${video.videoHeight}`;
      setAspectRatio((prev) => (prev === nextRatio ? prev : nextRatio));
    }

    try {
      await video.play();
    } catch (playErr) {
      throw new Error(playErr?.message ? `Video playback failed: ${playErr.message}` : 'Video playback was blocked.');
    }
  }, []);

  const startCamera = useCallback(
    async (mode = facingModeRef.current, deviceId = selectedDeviceIdRef.current, options = {}) => {
      const { userSelected = false } = options;
      setErrorMsg(null);
      stopStream();
      onResetSession();

      if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
        setErrorMsg(
          window.isSecureContext
            ? 'Camera API is unavailable in this browser. Switch to Analyze Video or use a modern browser.'
            : 'Camera access requires HTTPS or localhost.'
        );
        return;
      }

      const startToken = loopTokenRef.current;
      setIsStarting(true);

      let acquiredStream = null;
      try {
        const cleanMode = mode === 'environment' ? 'environment' : 'user';
        const autoPreferred =
          !userSelected && !deviceId ? pickPreferredPhysicalCamera(devicesRef.current, cleanMode) : null;
        const requestedDeviceId = (typeof deviceId === 'string' && deviceId.trim()) || autoPreferred?.deviceId || '';

        acquiredStream = await openCameraStream(cleanMode, requestedDeviceId);
        if (!mountedRef.current || startToken !== loopTokenRef.current) {
          stopMediaStream(acquiredStream);
          return;
        }

        const track = acquiredStream.getVideoTracks()[0] || null;
        streamRef.current = acquiredStream;
        activeTrackLabelRef.current = track?.label || '';

        const activeId = track?.getSettings?.().deviceId;
        if (activeId && activeId !== selectedDeviceIdRef.current) {
          selectedDeviceIdRef.current = activeId;
          setSelectedDeviceId(activeId);
        }

        const resolvedFacingRaw = String(track?.getSettings?.()?.facingMode || '').toLowerCase();
        const resolvedFacing =
          resolvedFacingRaw === 'environment' || isRearCameraLabel(track?.label)
            ? 'environment'
            : resolvedFacingRaw === 'user'
              ? 'user'
              : cleanMode;
        if (resolvedFacing !== facingModeRef.current) {
          facingModeRef.current = resolvedFacing;
          setFacingMode(resolvedFacing);
        }
        const trackMirrored = shouldMirrorCameraTrack(track, resolvedFacing);
        setIsTrackMirrored(trackMirrored);

        if (track && typeof track.getCapabilities === 'function') {
          try {
            const caps = track.getCapabilities();
            setAeSupported(
              Boolean(caps?.exposureMode?.includes('manual') || caps?.whiteBalanceMode?.includes('manual'))
            );
          } catch {
            setAeSupported(false);
          }
        }

        const video = videoRef.current;
        if (!video) {
          stopMediaStream(acquiredStream);
          streamRef.current = null;
          setIsStarting(false);
          return;
        }

        await attachAndPlayStream(video, acquiredStream);
        if (!mountedRef.current || startToken !== loopTokenRef.current) {
          stopMediaStream(acquiredStream);
          if (streamRef.current === acquiredStream) streamRef.current = null;
          return;
        }

        setIsStarting(false);
        setIsStreaming(true);
        startProcessingLoop(trackMirrored, 'camera', track);

        // Refresh device labels non-blockingly after video is already streaming.
        // If Windows/Chrome defaulted to a virtual/IR camera before labels were granted, swap cleanly if possible.
        void refreshDevices().then(async (updatedDevices) => {
          if (!mountedRef.current || startToken !== loopTokenRef.current) return;
          if (!userSelected && !requestedDeviceId && track && (isVirtualCameraLabel(track.label) || isInfraredCameraLabel(track.label))) {
            const betterCam = pickPreferredPhysicalCamera(updatedDevices, cleanMode);
            const currentId = track.getSettings?.().deviceId;
            if (betterCam?.deviceId && betterCam.deviceId !== currentId) {
              try {
                const betterStream = await openCameraStream(cleanMode, betterCam.deviceId);
                if (!mountedRef.current || startToken !== loopTokenRef.current) {
                  stopMediaStream(betterStream);
                  return;
                }
                const betterTrack = betterStream.getVideoTracks()[0] || null;
                const oldStream = streamRef.current;
                streamRef.current = betterStream;
                activeTrackLabelRef.current = betterTrack?.label || '';
                selectedDeviceIdRef.current = betterCam.deviceId;
                setSelectedDeviceId(betterCam.deviceId);
                const betterFacingRaw = String(betterTrack?.getSettings?.()?.facingMode || '').toLowerCase();
                const betterFacing =
                  betterFacingRaw === 'environment' || isRearCameraLabel(betterTrack?.label)
                    ? 'environment'
                    : betterFacingRaw === 'user'
                      ? 'user'
                      : cleanMode;
                if (betterFacing !== facingModeRef.current) {
                  facingModeRef.current = betterFacing;
                  setFacingMode(betterFacing);
                }
                const betterMirrored = shouldMirrorCameraTrack(betterTrack, betterFacing);
                setIsTrackMirrored(betterMirrored);
                const liveVideo = videoRef.current;
                if (liveVideo) {
                  await attachAndPlayStream(liveVideo, betterStream);
                }
                stopMediaStream(oldStream);
                startProcessingLoop(betterMirrored, 'camera', betterTrack);
              } catch {
                // Keep the already-playing stream if swapping fails
              }
            }
          }
        });
      } catch (err) {
        stopMediaStream(acquiredStream);
        if (streamRef.current === acquiredStream) streamRef.current = null;
        if (!mountedRef.current || startToken !== loopTokenRef.current) return;
        setIsStarting(false);
        setIsStreaming(false);
        setErrorMsg(formatCameraError(err));
      }
    },
    [attachAndPlayStream, onResetSession, openCameraStream, refreshDevices, startProcessingLoop, stopStream]
  );

  const toggleAeLock = async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track) return;
    const next = !aeLocked;
    try {
      await track.applyConstraints({
        advanced: [
          {
            exposureMode: next ? 'manual' : 'continuous',
            whiteBalanceMode: next ? 'manual' : 'continuous'
          }
        ]
      });
      setAeLocked(next);
    } catch {
      setAeSupported(false);
    }
  };

  const handleFlipCamera = () => {
    const nextMode = facingMode === 'user' ? 'environment' : 'user';
    setFacingMode(nextMode);
    facingModeRef.current = nextMode;
    setIsTrackMirrored(nextMode === 'user');
    selectedDeviceIdRef.current = '';
    setSelectedDeviceId('');
    if ((isStreaming || isStarting) && sourceMode === 'camera') {
      void startCamera(nextMode, '', { userSelected: false });
    }
  };

  const handleSelectDevice = (e) => {
    const nextId = e.target.value;
    selectedDeviceIdRef.current = nextId;
    setSelectedDeviceId(nextId);
    const picked = devicesRef.current.find((d) => d.deviceId === nextId);
    if (picked && isRearCameraLabel(picked.label)) {
      facingModeRef.current = 'environment';
      setFacingMode('environment');
      setIsTrackMirrored(false);
    }
    if (isStreaming && sourceMode === 'camera') {
      void startCamera(facingModeRef.current, nextId, { userSelected: Boolean(nextId) });
    }
  };

  const loadVideoFile = useCallback(
    async (file) => {
      if (!file) return;
      stopStream();
      onResetSession();
      onSourceModeChange('video');
      sourceModeRef.current = 'video';
      if (videoUrlRef.current) {
        URL.revokeObjectURL(videoUrlRef.current);
      }

      const url = URL.createObjectURL(file);
      videoUrlRef.current = url;
      onVideoFileNameChange?.(file.name);
      setErrorMsg(null);
      setIsStarting(true);

      const loadToken = loopTokenRef.current;
      const video = videoRef.current;
      if (!video) {
        setIsStarting(false);
        return;
      }

      try {
        video.srcObject = null;
        video.playsInline = true;
        video.muted = true;
        video.loop = true;
        video.src = url;
        video.load();

        await waitForVideoMetadata(video, 8000);
        if (!mountedRef.current || loadToken !== loopTokenRef.current) return;

        if (video.videoWidth > 0 && video.videoHeight > 0) {
          setAspectRatio(`${video.videoWidth} / ${video.videoHeight}`);
        }

        await video.play();
        if (!mountedRef.current || loadToken !== loopTokenRef.current) return;

        setIsStarting(false);
        setIsStreaming(true);
        startProcessingLoop(false, 'video', null);
      } catch (err) {
        if (!mountedRef.current || loadToken !== loopTokenRef.current) return;
        setIsStarting(false);
        setIsStreaming(false);
        setErrorMsg(err instanceof Error ? `Could not play video: ${err.message}` : 'Could not play selected video.');
      }
    },
    [onResetSession, onSourceModeChange, onVideoFileNameChange, startProcessingLoop, stopStream]
  );

  useImperativeHandle(
    ref,
    () => ({
      switchToCamera: () => {
        stopStream();
        setErrorMsg(null);
        setAspectRatio('4 / 3');
        onSourceModeChange('camera');
      },
      loadVideoFile: (file) => {
        void loadVideoFile(file);
      }
    }),
    [loadVideoFile, onSourceModeChange, stopStream]
  );

  const togglePlayPause = () => {
    const video = videoRef.current;
    if (sourceMode === 'camera') {
      if (isStreaming || isStarting) stopStream();
      else void startCamera(facingMode, selectedDeviceId);
    } else if (video && video.src) {
      if (isStreaming) {
        loopTokenRef.current += 1;
        video.pause();
        setIsStreaming(false);
      } else {
        setErrorMsg(null);
        video
          .play()
          .then(() => {
            if (!mountedRef.current) return;
            setIsStreaming(true);
            startProcessingLoop(false, 'video', null);
          })
          .catch((err) => {
            if (!mountedRef.current) return;
            setErrorMsg(err instanceof Error ? `Could not resume video: ${err.message}` : 'Video playback error.');
          });
      }
    } else {
      setErrorMsg('Select a video file using Analyze Video above to begin.');
    }
  };

  const isMirrored = sourceMode === 'camera' && isTrackMirrored;
  const badgeMeta =
    trackingState === 'locked'
      ? { label: 'Face Aligned', cls: 'bg-emerald-950/80 text-emerald-200 border-emerald-400/40' }
      : trackingState === 'hold_still'
        ? { label: 'Hold Still', cls: 'bg-amber-950/80 text-amber-200 border-amber-400/40' }
        : trackingState === 'low_light'
          ? { label: 'More Light', cls: 'bg-amber-950/80 text-amber-200 border-amber-400/40' }
          : trackingState === 'calibrating'
            ? { label: 'Scanning…', cls: 'bg-slate-950/80 text-sky-200 border-sky-400/35' }
            : modelState === 'loading'
              ? { label: 'Loading Tracker…', cls: 'bg-slate-950/80 text-sky-200 border-sky-400/35' }
              : { label: 'Center Face', cls: 'bg-slate-950/80 text-slate-200 border-slate-500/40' };

  return (
    <div className="flex h-full flex-col gap-3">
      {/* Natural aspect-ratio camera container (4:3 default, adapts dynamically to live videoWidth/videoHeight) */}
      <div
        style={{ aspectRatio }}
        className="ps-camera-viewport relative w-full overflow-hidden"
      >
        <video
          ref={videoRef}
          playsInline
          muted
          className={`h-full w-full object-cover ${isMirrored ? '-scale-x-100' : ''}`}
        />
        <canvas ref={overlayCanvasRef} className="pointer-events-none absolute inset-0 h-full w-full object-cover" />

        {!isStreaming && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2.5 bg-slate-950/75 p-5 text-center">
            <div className="flex h-11 w-11 items-center justify-center rounded-full bg-white/15 text-white">
              {isStarting ? (
                <Loader2 className="h-5 w-5 animate-spin" />
              ) : (
                <Camera className="h-5 w-5" />
              )}
            </div>
            <p className="text-sm font-semibold text-white">
              {isStarting
                ? sourceMode === 'camera'
                  ? 'Starting camera…'
                  : 'Loading video…'
                : sourceMode === 'camera'
                  ? 'Ready to Scan'
                  : videoFileName
                    ? `Paused: ${videoFileName}`
                    : 'Select a video file to analyze'}
            </p>
            <p className="max-w-xs text-xs text-slate-200">
              {isStarting
                ? 'Approve camera access if prompted.'
                : 'Center your face in even light and hold still for 5 seconds.'}
            </p>
          </div>
        )}

        {isStreaming && (
          <div className="pointer-events-none absolute inset-x-3 top-3 flex items-center justify-between gap-2">
            <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${badgeMeta.cls}`}>
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
              {badgeMeta.label}
            </span>
            {bufferProgress < 1 && (
              <span className="rounded-full border border-slate-500/40 bg-slate-950/80 px-2.5 py-1 text-xs font-semibold text-sky-200 tabular-nums">
                {Math.round(bufferProgress * 100)}%
              </span>
            )}
          </div>
        )}
      </div>

      {placeholderNotice && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <span>{placeholderNotice.message}</span>
          {placeholderNotice.altDevice && (
            <button
              type="button"
              onClick={() => {
                const targetId = placeholderNotice.altDevice.deviceId;
                selectedDeviceIdRef.current = targetId;
                setSelectedDeviceId(targetId);
                void startCamera(facingMode, targetId, { userSelected: true });
              }}
              className="shrink-0 rounded-full bg-amber-600 px-3 py-1 text-xs font-semibold text-white transition hover:bg-amber-700"
            >
              Switch to {placeholderNotice.altDevice.label || 'Webcam'}
            </button>
          )}
        </div>
      )}

      {modelError && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <span>{modelError}</span>
          <button
            type="button"
            onClick={() => initFaceLandmarker(false)}
            className="shrink-0 rounded-full border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50"
          >
            Retry Tracker
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errorMsg}
        </div>
      )}

      {/* Compact Control Bar directly under the video frame */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={togglePlayPause}
          className={`inline-flex flex-1 items-center justify-center gap-1.5 px-4 py-2 text-xs font-semibold ${
            isStreaming || isStarting ? 'ps-btn-stop' : 'ps-btn-primary'
          }`}
        >
          {isStarting ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Cancel
            </>
          ) : isStreaming ? (
            <>
              <Pause className="h-3.5 w-3.5" />
              Stop Scan
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5 fill-current" />
              {sourceMode === 'camera' ? 'Start Scan' : videoFileName ? 'Resume Video' : 'Start Scan'}
            </>
          )}
        </button>

        {sourceMode === 'camera' && (
          <button
            type="button"
            onClick={handleFlipCamera}
            className="ps-btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium"
            title="Switch front or rear camera"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Flip Camera
          </button>
        )}

        {aeSupported && (
          <button
            type="button"
            onClick={() => void toggleAeLock()}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-2 text-xs font-medium transition ${
              aeLocked
                ? 'border-blue-300 bg-blue-50 text-blue-700'
                : 'ps-btn-secondary'
            }`}
            title="Lock camera exposure for steadier readings"
          >
            {aeLocked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
            AE Lock
          </button>
        )}

        <button
          type="button"
          onClick={onResetSession}
          className="ps-btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium"
          title="Reset current scan"
        >
          Reset
        </button>
      </div>

      {sourceMode === 'camera' && devices.length > 1 && (
        <div className="flex items-center gap-2">
          <label htmlFor="camera-device-select" className="shrink-0 text-[11px] font-medium text-slate-500">
            Camera
          </label>
          <select
            id="camera-device-select"
            value={selectedDeviceId}
            onChange={handleSelectDevice}
            className="ps-select w-full px-2.5 py-1 text-xs"
          >
            <option value="">Default ({facingMode === 'user' ? 'Front' : 'Rear'}) Camera</option>
            {devices.map((dev, idx) => (
              <option key={dev.deviceId} value={dev.deviceId}>
                {dev.label || `Camera ${idx + 1}`}
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
});

export default CameraFeed;
