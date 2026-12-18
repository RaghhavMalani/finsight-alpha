import { Html, Line, OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";
import type { PhaseSeries } from "./contracts";

/** Pull the camera back on narrow canvases so all three axes and their labels stay in view. */
function FitCamera() {
  const { camera, size, invalidate } = useThree();
  useEffect(() => {
    const k = Math.max(1, Math.min(2.2, 1.25 / (size.width / size.height)));
    camera.position.set(5.2 * k, 4.2 * k, 5.6 * k);
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, size.width, size.height, invalidate]);
  return null;
}

/** Development points and holdout points, coloured by the frozen plan (make_plan). */
const DEV = new THREE.Color("#5B8DB8");
const HOLD = new THREE.Color("#F0A929");

export default function PhaseSpace3D({
  phase,
  reducedMotion,
}: {
  phase: PhaseSeries;
  reducedMotion: boolean;
}) {
  const { positions, colors } = useMemo(() => {
    const coords = [1, 2, 3].map((k) => phase.points.map((p) => p[k] as number));
    const lo = Math.min(...coords.flat());
    const hi = Math.max(...coords.flat());
    const s = (v: number) => ((v - lo) / (hi - lo || 1)) * 4 - 2;
    const positions = new Float32Array(phase.points.length * 3);
    const colors = new Float32Array(phase.points.length * 3);
    phase.points.forEach((p, i) => {
      positions.set([s(p[1]), s(p[2]), s(p[3])], i * 3);
      const c = p[4] === 1 ? HOLD : DEV;
      colors.set([c.r, c.g, c.b], i * 3);
    });
    return { positions, colors };
  }, [phase]);
  // Labels mount after the canvas has connected its events: drei Html re-creates its root when its
  // DOM target changes, and a label mounted before that would stay empty.
  const [ready, setReady] = useState(false);
  const axes: [string, [number, number, number]][] = [
    ["x(t)", [2.35, -2, -2]],
    ["x(t−20)", [-2, 2.35, -2]],
    ["x(t−40)", [-2, -2, 2.35]],
  ];
  return (
    <Canvas
      camera={{ position: [5.2, 4.2, 5.6], fov: 42 }}
      dpr={[1, 2]}
      frameloop={reducedMotion ? "demand" : "always"}
      onCreated={() => setReady(true)}
    >
      <color attach="background" args={["#070A0C"]} />
      <FitCamera />
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[positions, 3]} />
          <bufferAttribute attach="attributes-color" args={[colors, 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.055} vertexColors sizeAttenuation />
      </points>
      <Line
        points={[
          [-2, -2, -2],
          [2.2, -2, -2],
        ]}
        color="#5A6B77"
        lineWidth={1}
      />
      <Line
        points={[
          [-2, -2, -2],
          [-2, 2.2, -2],
        ]}
        color="#5A6B77"
        lineWidth={1}
      />
      <Line
        points={[
          [-2, -2, -2],
          [-2, -2, 2.2],
        ]}
        color="#5A6B77"
        lineWidth={1}
      />
      {ready &&
        axes.map(([name, at]) => (
          <Html key={name} position={at} center>
            <span className="d05-axis3d" data-num-exempt="axis">
              {name}
            </span>
          </Html>
        ))}
      <OrbitControls
        enablePan={false}
        autoRotate={!reducedMotion}
        autoRotateSpeed={0.6}
        makeDefault
      />
    </Canvas>
  );
}
