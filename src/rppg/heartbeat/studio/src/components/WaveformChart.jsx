import { useEffect, useRef, useState } from 'react';

export default function WaveformChart({ waveform, locked }) {
  const scopeRef = useRef(null);
  const canvasRef = useRef(null);
  const [sizeTick, setSizeTick] = useState(0);
  const data = waveform || [];

  useEffect(() => {
    const scope = scopeRef.current;
    if (!scope || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => setSizeTick((n) => n + 1));
    ro.observe(scope);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(200, Math.floor(rect.width));
    const h = Math.max(100, Math.floor(rect.height));

    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);
    // Keep canvas background completely transparent so the Liquid Glass surface shows through
    ctx.clearRect(0, 0, w, h);

    if (data.length < 2) {
      ctx.fillStyle = '#64748B';
      ctx.font = '12.5px -apple-system, BlinkMacSystemFont, "SF Pro Display", Inter, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Start a scan to view your live pulse wave', w / 2, h / 2 + 4);
      ctx.restore();
      return;
    }

    let min = Infinity;
    let max = -Infinity;
    for (const v of data) {
      if (v < min) min = v;
      if (v > max) max = v;
    }
    const span = Math.max(0.5, max - min);
    const padY = 16;
    const plotH = Math.max(20, h - padY * 2);

    const pts = data.map((val, i) => ({
      x: (i / (data.length - 1)) * w,
      y: h - padY - ((val - min) / span) * plotH
    }));

    const buildCurvePath = () => {
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      if (pts.length === 2) {
        ctx.lineTo(pts[1].x, pts[1].y);
        return;
      }
      for (let i = 1; i < pts.length - 1; i += 1) {
        const mx = (pts[i].x + pts[i + 1].x) * 0.5;
        const my = (pts[i].y + pts[i + 1].y) * 0.5;
        ctx.quadraticCurveTo(pts[i].x, pts[i].y, mx, my);
      }
      const last = pts[pts.length - 1];
      ctx.lineTo(last.x, last.y);
    };

    // Ultra-light fading red vertical gradient fill underneath the curve
    const grad = ctx.createLinearGradient(0, padY * 0.5, 0, h);
    grad.addColorStop(0, 'rgba(220, 38, 38, 0.12)');
    grad.addColorStop(1, 'rgba(220, 38, 38, 0)');

    buildCurvePath();
    ctx.lineTo(w, h);
    ctx.lineTo(0, h);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Crisp cardiac red heartbeat stroke with subtle soft red glow
    ctx.save();
    buildCurvePath();
    ctx.strokeStyle = '#DC2626';
    ctx.lineWidth = 2.5;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.shadowColor = 'rgba(220, 38, 38, 0.30)';
    ctx.shadowBlur = 8;
    ctx.shadowOffsetX = 0;
    ctx.shadowOffsetY = 0;
    ctx.stroke();
    ctx.restore();

    ctx.restore();
  }, [data, locked, sizeTick]);

  const isMeasuring = data.length >= 2;
  const badgeCls = locked
    ? 'bg-red-50/85 text-red-700 border border-red-200/80'
    : isMeasuring
      ? 'bg-red-50/80 text-red-600 border border-red-200/70'
      : 'bg-white/65 text-slate-600 border border-slate-200/80';
  const dotCls = locked
    ? 'bg-[#DC2626]'
    : isMeasuring
      ? 'bg-[#DC2626]'
      : 'bg-slate-400';

  return (
    <section className="ps-wave-card p-4" aria-labelledby="ps-wave-heading">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h2 id="ps-wave-heading" className="text-sm font-semibold text-slate-900">
          Live Pulse Wave
        </h2>
        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${badgeCls}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${dotCls}`} />
          {locked ? 'Locked' : isMeasuring ? 'Measuring' : 'Idle'}
        </span>
      </div>
      <div ref={scopeRef} className="ps-wave-scope h-36 w-full">
        <canvas ref={canvasRef} className="block h-full w-full" />
      </div>
    </section>
  );
}
