import { useEffect, useState, useRef } from "react";
import "./PerfMonitor.styles.css";

export function PerfMonitor() {
  const [fps, setFps] = useState(0);
  const [latency, setLatency] = useState(0);
  const framesRef = useRef(0);
  // Seeded when the loop starts, not at construction: `useRef(performance.now())`
  // reads the clock on every render even though only the first value is kept,
  // and a value sampled at first render would be stale by the time the effect
  // actually runs.
  const lastTimeRef = useRef(0);
  const requestRef = useRef<number | null>(null);

  const isEnabled = import.meta.env.VITE_DEBUG_PERF === "true" || import.meta.env.DEV;

  useEffect(() => {
    if (!isEnabled) return;

    // rAF timestamps share performance.now()'s origin, so this is the right
    // baseline for the first measurement window.
    lastTimeRef.current = performance.now();
    framesRef.current = 0;

    const loop = (time: number) => {
      framesRef.current++;
      if (time > lastTimeRef.current + 1000) {
        setFps(Math.round((framesRef.current * 1000) / (time - lastTimeRef.current)));
        setLatency(Math.round(1000 / ((framesRef.current * 1000) / (time - lastTimeRef.current))));
        framesRef.current = 0;
        lastTimeRef.current = time;
      }
      requestRef.current = requestAnimationFrame(loop);
    };

    requestRef.current = requestAnimationFrame(loop);
    return () => {
      if (requestRef.current) cancelAnimationFrame(requestRef.current);
    };
  }, [isEnabled]);

  if (!isEnabled) return null;

  return (
    <div
      className={`perf-monitor__s2 perf-monitor--${fps < 30 ? "slow" : "ok"}`}
    >
      <span>{fps} FPS</span>
      <span className="perf-monitor__s1">{latency}ms/frame</span>
    </div>
  );
}
