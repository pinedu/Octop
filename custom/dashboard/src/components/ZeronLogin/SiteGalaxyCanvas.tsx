import { useEffect, useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";

type GalaxyIconKind =
  | "gate"
  | "crane"
  | "shield"
  | "prism"
  | "audit"
  | "scale";

interface GalaxyNodeDef {
  id: string;
  labelKey: string;
  fallbackLabel: string;
  baseAngle: number;
  rMul: number;
  yLift: number;
  color: string;
  icon: GalaxyIconKind;
}

const GALAXY_NODE_DEFS: readonly GalaxyNodeDef[] = [
  {
    id: "labor",
    labelKey: "login.galaxy.labor",
    fallbackLabel: "实名进场",
    baseAngle: -Math.PI * 0.78,
    rMul: 1.0,
    yLift: 0.07,
    color: "#38BDF8",
    icon: "gate",
  },
  {
    id: "execution",
    labelKey: "login.galaxy.execution",
    fallbackLabel: "现场施工",
    baseAngle: -Math.PI * 0.44,
    rMul: 0.96,
    yLift: 0.14,
    color: "#60A5FA",
    icon: "crane",
  },
  {
    id: "safety",
    labelKey: "login.galaxy.safety",
    fallbackLabel: "安全 HSE",
    baseAngle: -Math.PI * 0.11,
    rMul: 1.03,
    yLift: 0.04,
    color: "#34D399",
    icon: "shield",
  },
  {
    id: "quality",
    labelKey: "login.galaxy.quality",
    fallbackLabel: "质量技术",
    baseAngle: Math.PI * 0.22,
    rMul: 0.97,
    yLift: -0.08,
    color: "#818CF8",
    icon: "prism",
  },
  {
    id: "visa",
    labelKey: "login.galaxy.visa",
    fallbackLabel: "签证审计",
    baseAngle: Math.PI * 0.56,
    rMul: 1.04,
    yLift: -0.02,
    color: "#FBBF24",
    icon: "audit",
  },
  {
    id: "payroll",
    labelKey: "login.galaxy.payroll",
    fallbackLabel: "薪资结算",
    baseAngle: Math.PI * 0.89,
    rMul: 0.98,
    yLift: -0.1,
    color: "#F59E0B",
    icon: "scale",
  },
];

// Flagship cross-domain synergy arcs: Real-name Attendance <-> Site Visa Audit <-> Payroll
const CROSS_LINKS: ReadonlyArray<[number, number, string]> = [
  [0, 4, "#FBBF24"],
  [0, 5, "#38BDF8"],
  [4, 5, "#F59E0B"],
];

interface StarSeed {
  inDisk: boolean;
  angle: number;
  radius: number;
  y: number;
  size: number;
  harmonic: number;
  phase0: number;
  tint: "gold" | "cyan" | "white";
}

const STARS: readonly StarSeed[] = Array.from({ length: 130 }, (_, i) => {
  const frac = (n: number) => {
    const v = Math.sin(i * n + 17.3) * 43758.5453;
    return v - Math.floor(v);
  };
  const inDisk = i < 90;
  return {
    inDisk,
    angle: frac(127.1) * Math.PI * 2,
    radius: inDisk ? 0.34 + frac(269.5) * 1.12 : 0.15 + frac(269.5) * 1.45,
    y: inDisk ? (frac(419.2) - 0.5) * 0.24 : (frac(419.2) - 0.5) * 1.35,
    size: 0.65 + (i % 7) * 0.23,
    harmonic: (i % 2) + 1,
    phase0: frac(269.5) * Math.PI * 2,
    tint: i % 9 === 0 ? "gold" : i % 3 === 0 ? "cyan" : "white",
  };
});

const LOOP_DURATION_MS = 8500;

function drawNodeIcon(
  ctx: CanvasRenderingContext2D,
  icon: GalaxyIconKind,
  x: number,
  y: number,
  size: number,
  color: string,
): void {
  ctx.save();
  ctx.translate(x, y);
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = Math.max(1.2, size * 0.14);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const r = size * 0.52;

  switch (icon) {
    case "gate":
      ctx.beginPath();
      ctx.arc(0, -r * 0.34, r * 0.34, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(0, r * 0.72, r * 0.62, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
      break;
    case "crane":
      ctx.beginPath();
      ctx.moveTo(-r * 0.45, r * 0.65);
      ctx.lineTo(-r * 0.45, -r * 0.65);
      ctx.lineTo(r * 0.75, -r * 0.65);
      ctx.moveTo(-r * 0.72, -r * 0.65);
      ctx.lineTo(-r * 0.45, -r * 0.65);
      ctx.moveTo(r * 0.38, -r * 0.65);
      ctx.lineTo(r * 0.38, r * 0.12);
      ctx.moveTo(-r * 0.75, r * 0.65);
      ctx.lineTo(r * 0.45, r * 0.65);
      ctx.stroke();
      break;
    case "shield":
      ctx.beginPath();
      ctx.moveTo(0, -r * 0.78);
      ctx.lineTo(r * 0.66, -r * 0.42);
      ctx.lineTo(r * 0.56, r * 0.25);
      ctx.quadraticCurveTo(0, r * 0.82, 0, r * 0.82);
      ctx.quadraticCurveTo(0, r * 0.82, -r * 0.56, r * 0.25);
      ctx.lineTo(-r * 0.66, -r * 0.42);
      ctx.closePath();
      ctx.stroke();
      break;
    case "prism":
      ctx.beginPath();
      for (let k = 0; k < 6; k++) {
        const a = (k * Math.PI) / 3 - Math.PI / 2;
        const px = Math.cos(a) * r * 0.78;
        const py = Math.sin(a) * r * 0.78;
        if (k === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(0, r * 0.78);
      ctx.moveTo(0, 0);
      ctx.lineTo(r * 0.68, -r * 0.39);
      ctx.moveTo(0, 0);
      ctx.lineTo(-r * 0.68, -r * 0.39);
      ctx.stroke();
      break;
    case "audit":
      ctx.beginPath();
      ctx.arc(-r * 0.12, -r * 0.12, r * 0.54, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(r * 0.28, r * 0.28);
      ctx.lineTo(r * 0.72, r * 0.72);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(-r * 0.12, -r * 0.12, r * 0.16, 0, Math.PI * 2);
      ctx.fill();
      break;
    case "scale":
      ctx.beginPath();
      ctx.moveTo(0, -r * 0.65);
      ctx.lineTo(0, r * 0.68);
      ctx.moveTo(-r * 0.42, r * 0.68);
      ctx.lineTo(r * 0.42, r * 0.68);
      ctx.moveTo(-r * 0.72, -r * 0.32);
      ctx.lineTo(r * 0.72, -r * 0.32);
      ctx.moveTo(-r * 0.72, -r * 0.32);
      ctx.lineTo(-r * 0.9, r * 0.2);
      ctx.lineTo(-r * 0.54, r * 0.2);
      ctx.closePath();
      ctx.moveTo(r * 0.72, -r * 0.32);
      ctx.lineTo(r * 0.54, r * 0.2);
      ctx.lineTo(r * 0.9, r * 0.2);
      ctx.closePath();
      ctx.stroke();
      break;
  }
  ctx.restore();
}

/**
 * Seamless 60fps 3D Construction-Site Business Galaxy closed-loop canvas.
 *
 * Every animation term is an exact integer harmonic of phase in [0, 2*PI),
 * guaranteeing zero cut/snap forever. Automatically pauses when hidden and
 * respects `prefers-reduced-motion`.
 */
export default function SiteGalaxyCanvas({
  className,
}: {
  className?: string;
}) {
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const labels = useMemo(
    () => ({
      core: t("login.galaxy.core", "语义本体中枢"),
      nodes: GALAXY_NODE_DEFS.map((n) => t(n.labelKey, n.fallbackLabel)),
    }),
    [t],
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext("2d");
    } catch {
      return;
    }
    if (!ctx) return;
    const context = ctx;

    const reducedMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let rafId = 0;
    let width = Math.max(320, Math.round(canvas.clientWidth || 760));
    let height = Math.max(300, Math.round(canvas.clientHeight || 720));
    let mx = 0;
    let my = 0;
    let targetMx = 0;
    let targetMy = 0;
    let hoveredIdx = -1;
    let projectedNodes: Array<{ idx: number; x: number; y: number }> = [];
    const startTime = performance.now();

    const syncCanvasSize = () => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width > 10 && rect.height > 10) {
        width = Math.round(rect.width);
        height = Math.round(rect.height);
      }
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const targetW = Math.round(width * dpr);
      const targetH = Math.round(height * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
    };

    const drawFrame = (now: number) => {
      syncCanvasSize();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const phase = reducedMotion
        ? 0.85
        : (((now - startTime) % LOOP_DURATION_MS) / LOOP_DURATION_MS) *
          Math.PI *
          2;

      mx += (targetMx - mx) * 0.06;
      my += (targetMy - my) * 0.06;

      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      context.fillStyle = "#03060E";
      context.fillRect(0, 0, width, height);

      const cx = width * 0.5;
      const cy = height * 0.5;
      const R = Math.min(width, height) * 0.375;

      // 1. Smoothly breathing volumetric cosmic nebula gradients
      const nebulaBlobs: ReadonlyArray<
        [number, number, number, string, string]
      > = [
        [
          cx - R * 0.42 + Math.cos(phase) * R * 0.14,
          cy - R * 0.28 + Math.sin(phase) * R * 0.1,
          R * 1.75,
          "rgba(22, 119, 255, 0.30)",
          "rgba(14, 165, 233, 0.10)",
        ],
        [
          cx + R * 0.45 - Math.cos(phase) * R * 0.14,
          cy + R * 0.32 - Math.sin(phase) * R * 0.1,
          R * 1.55,
          "rgba(79, 70, 229, 0.24)",
          "rgba(37, 99, 235, 0.08)",
        ],
        [
          cx + R * 0.48 + Math.sin(phase) * R * 0.12,
          cy - R * 0.36 + Math.cos(phase) * R * 0.08,
          R * 1.25,
          "rgba(245, 158, 11, 0.18)",
          "rgba(251, 191, 36, 0.05)",
        ],
      ];

      for (const [bx, by, br, c0, c1] of nebulaBlobs) {
        const g = context.createRadialGradient(bx, by, 8, bx, by, br);
        g.addColorStop(0, c0);
        g.addColorStop(0.45, c1);
        g.addColorStop(1, "rgba(3, 6, 14, 0)");
        context.fillStyle = g;
        context.fillRect(0, 0, width, height);
      }

      // 2. 3D perspective projection (gentle harmonic float + cursor tilt)
      const tiltX = 0.56 + Math.sin(phase) * 0.025 + my * 0.22;
      const rollZ = -0.17 + Math.cos(phase) * 0.015;
      const yawY = mx * 0.4;
      const cX = Math.cos(tiltX);
      const sX = Math.sin(tiltX);
      const cY = Math.cos(yawY);
      const sY = Math.sin(yawY);
      const cZ = Math.cos(rollZ);
      const sZ = Math.sin(rollZ);

      const project = (x: number, y: number, z: number) => {
        const x1 = x * cY - z * sY;
        const z1 = x * sY + z * cY;
        const y2 = y * cX - z1 * sX;
        const z2 = y * sX + z1 * cX;
        const x3 = x1 * cZ - y2 * sZ;
        const y3 = x1 * sZ + y2 * cZ;
        const p = 4.2 / (4.2 - z2 * 0.72);
        return { x: cx + x3 * R * p, y: cy - y3 * R * p, z: z2, p };
      };

      // 3. Deep 3D starfield & orbital dust
      for (const s of STARS) {
        const a = s.angle + (s.inDisk ? Math.sin(phase + s.phase0) * 0.08 : 0);
        const pt = project(Math.cos(a) * s.radius, s.y, Math.sin(a) * s.radius);
        const tw = 0.45 + 0.55 * Math.sin(phase * s.harmonic + s.phase0);
        const al = Math.max(0.12, Math.min(0.92, (pt.z + 1.5) / 2.6)) * tw;
        context.fillStyle =
          s.tint === "gold"
            ? `rgba(253, 224, 71, ${(al * 0.72).toFixed(3)})`
            : s.tint === "cyan"
              ? `rgba(125, 211, 252, ${(al * 0.65).toFixed(3)})`
              : `rgba(226, 232, 240, ${(al * 0.48).toFixed(3)})`;
        context.beginPath();
        context.arc(pt.x, pt.y, s.size * pt.p, 0, Math.PI * 2);
        context.fill();
      }

      // 4. Concentric 3D orbital galaxy tracks
      const drawOrbitTrack = (
        radius: number,
        yOff: number,
        lineWidth: number,
        strokeStyle: string,
        dash: number[] = [],
      ) => {
        context.save();
        context.beginPath();
        const steps = 112;
        for (let i = 0; i <= steps; i++) {
          const a = (i / steps) * Math.PI * 2;
          const pt = project(Math.cos(a) * radius, yOff, Math.sin(a) * radius);
          if (i === 0) context.moveTo(pt.x, pt.y);
          else context.lineTo(pt.x, pt.y);
        }
        context.closePath();
        context.setLineDash(dash);
        context.lineWidth = lineWidth;
        context.strokeStyle = strokeStyle;
        context.stroke();
        context.restore();
      };

      drawOrbitTrack(1.24, -0.02, 0.8, "rgba(148, 197, 255, 0.08)", [2, 8]);
      drawOrbitTrack(1.0, 0.0, 1.35, "rgba(56, 189, 248, 0.24)");
      drawOrbitTrack(0.98, 0.0, 4.5, "rgba(22, 119, 255, 0.06)");
      drawOrbitTrack(0.62, 0.03, 0.85, "rgba(96, 165, 250, 0.14)", [3, 6]);

      // 5. Compute 3D positions of the 6 site business lifecycle nodes
      const nodePts = GALAXY_NODE_DEFS.map((n, i) => {
        const a = n.baseAngle + Math.sin(phase + (i * Math.PI) / 3) * 0.045;
        const y = n.yLift + Math.cos(phase + (i * Math.PI) / 3) * 0.035;
        const x3 = Math.cos(a) * n.rMul;
        const z3 = Math.sin(a) * n.rMul;
        const pt = project(x3, y, z3);
        const waveAngle = -Math.PI * 0.78 + phase;
        const diff = Math.atan2(
          Math.sin(a - waveAngle),
          Math.cos(a - waveAngle),
        );
        const glow = hoveredIdx === i ? 1.0 : Math.exp(-diff * diff * 3.8);
        return {
          ...n,
          label: labels.nodes[i],
          idx: i,
          x3,
          y3: y,
          z3,
          ...pt,
          angle: a,
          glow,
        };
      });

      projectedNodes = nodePts.map((n) => ({ idx: n.idx, x: n.x, y: n.y }));
      const corePt = project(0, Math.sin(phase) * 0.025, 0);

      // 6. Closed-loop filaments linking 01 -> 02 -> 03 -> 04 -> 05 -> 06 -> 01
      for (let i = 0; i < nodePts.length; i++) {
        const A = nodePts[i];
        const B = nodePts[(i + 1) % nodePts.length];
        const midA = Math.atan2(
          Math.sin(A.angle) + Math.sin(B.angle),
          Math.cos(A.angle) + Math.cos(B.angle),
        );
        const midR = (A.rMul + B.rMul) * 0.54;
        const M = project(
          Math.cos(midA) * midR,
          (A.y3 + B.y3) * 0.5 + 0.04,
          Math.sin(midA) * midR,
        );
        const segGlow = Math.max(A.glow, B.glow);
        const grad = context.createLinearGradient(A.x, A.y, B.x, B.y);
        grad.addColorStop(0, A.color + (segGlow > 0.35 ? "AA" : "44"));
        grad.addColorStop(1, B.color + (segGlow > 0.35 ? "AA" : "44"));
        context.beginPath();
        context.moveTo(A.x, A.y);
        context.quadraticCurveTo(M.x, M.y, B.x, B.y);
        context.strokeStyle = grad;
        context.lineWidth = 1.2 + segGlow * 1.4;
        context.stroke();
      }

      // 7. Continuous silky liquid-light comet streams following the closed 6-node loop
      const sampleLoop = (a: number) => {
        let wSum = 0;
        let rAcc = 0;
        let yAcc = 0;
        for (const n of nodePts) {
          const d = Math.atan2(Math.sin(a - n.angle), Math.cos(a - n.angle));
          const w = Math.exp(-d * d * 4.5);
          wSum += w;
          rAcc += n.rMul * w;
          yAcc += n.y3 * w;
        }
        const r = wSum > 0.001 ? rAcc / wSum : 1;
        const y = wSum > 0.001 ? yAcc / wSum : 0;
        return project(Math.cos(a) * r, y, Math.sin(a) * r);
      };

      const drawComet = (
        leadAngle: number,
        rgbHead: string,
        rgbTail: string,
        tailLenRad: number,
      ) => {
        const samples = 40;
        const pts: Array<{ frac: number; x: number; y: number; p: number }> = [];
        for (let s = 0; s <= samples; s++) {
          const f = s / samples;
          const sp = sampleLoop(leadAngle - f * tailLenRad);
          pts.push({ frac: f, x: sp.x, y: sp.y, p: sp.p });
        }
        context.save();
        context.globalCompositeOperation = "lighter";
        context.lineCap = "round";
        for (let s = 0; s < samples; s++) {
          const p0 = pts[s];
          const p1 = pts[s + 1];
          const fade = Math.pow(1 - p0.frac, 2.0);
          context.beginPath();
          context.moveTo(p0.x, p0.y);
          context.lineTo(p1.x, p1.y);
          context.strokeStyle = `rgba(${rgbTail}, ${(fade * 0.34).toFixed(3)})`;
          context.lineWidth = (1 - p0.frac * 0.7) * 9.5 * p0.p;
          context.stroke();

          context.beginPath();
          context.moveTo(p0.x, p0.y);
          context.lineTo(p1.x, p1.y);
          context.strokeStyle = `rgba(${rgbHead}, ${(fade * 0.92).toFixed(3)})`;
          context.lineWidth = (1 - p0.frac * 0.78) * 2.4 * p0.p;
          context.stroke();
        }
        const head = pts[0];
        const hg = context.createRadialGradient(
          head.x,
          head.y,
          0,
          head.x,
          head.y,
          16 * head.p,
        );
        hg.addColorStop(0, "rgba(255, 255, 255, 0.95)");
        hg.addColorStop(0.32, `rgba(${rgbHead}, 0.72)`);
        hg.addColorStop(0.65, `rgba(${rgbTail}, 0.28)`);
        hg.addColorStop(1, "rgba(0, 0, 0, 0)");
        context.fillStyle = hg;
        context.beginPath();
        context.arc(head.x, head.y, 16 * head.p, 0, Math.PI * 2);
        context.fill();
        context.restore();
      };

      drawComet(-Math.PI * 0.78 + phase, "224, 242, 254", "22, 119, 255", 0.96);
      drawComet(
        -Math.PI * 0.78 + phase + Math.PI,
        "254, 243, 199",
        "245, 158, 11",
        0.82,
      );

      // 8. Radial ontology synapses + seamless photon pulses
      for (const N of nodePts) {
        const ctrl = project(N.x3 * 0.5, N.y3 * 0.5 + 0.16, N.z3 * 0.5);
        const grad = context.createLinearGradient(corePt.x, corePt.y, N.x, N.y);
        grad.addColorStop(
          0,
          `rgba(56, 189, 248, ${(0.16 + N.glow * 0.34).toFixed(3)})`,
        );
        grad.addColorStop(1, N.color + (N.glow > 0.35 ? "99" : "30"));
        context.beginPath();
        context.moveTo(corePt.x, corePt.y);
        context.quadraticCurveTo(ctrl.x, ctrl.y, N.x, N.y);
        context.strokeStyle = grad;
        context.lineWidth = 0.9 + N.glow * 1.1;
        context.stroke();

        const u = (phase / (Math.PI * 2) + N.idx / 6) % 1;
        const fade = Math.sin(u * Math.PI);
        const inv = 1 - u;
        const px = inv * inv * corePt.x + 2 * inv * u * ctrl.x + u * u * N.x;
        const py = inv * inv * corePt.y + 2 * inv * u * ctrl.y + u * u * N.y;
        context.save();
        context.globalCompositeOperation = "lighter";
        const pg = context.createRadialGradient(px, py, 0, px, py, 9 * N.p);
        pg.addColorStop(0, `rgba(255, 255, 255, ${(fade * 0.9).toFixed(3)})`);
        pg.addColorStop(
          0.4,
          `rgba(56, 189, 248, ${(fade * 0.55).toFixed(3)})`,
        );
        pg.addColorStop(1, "rgba(0, 0, 0, 0)");
        context.fillStyle = pg;
        context.beginPath();
        context.arc(px, py, 9 * N.p, 0, Math.PI * 2);
        context.fill();
        context.restore();
      }

      // 9. Cross-domain synergy curves
      context.save();
      for (const [ia, ib, hex] of CROSS_LINKS) {
        const A = nodePts[ia];
        const B = nodePts[ib];
        const C = project(
          (A.x3 + B.x3) * 0.35,
          -0.18,
          (A.z3 + B.z3) * 0.35,
        );
        const active = hoveredIdx === ia || hoveredIdx === ib;
        context.beginPath();
        context.moveTo(A.x, A.y);
        context.quadraticCurveTo(C.x, C.y, B.x, B.y);
        context.setLineDash([4, 6]);
        context.lineDashOffset = -(phase / (Math.PI * 2)) * 40;
        context.strokeStyle = hex + (active ? "BB" : "42");
        context.lineWidth = active ? 1.6 : 1;
        context.stroke();
      }
      context.restore();

      // 10. Depth-sorted Central Holographic Core + 6 Business Planet Nodes
      type DrawItem =
        | { kind: "core"; z: number }
        | { kind: "node"; z: number; node: (typeof nodePts)[number] };
      const drawList: DrawItem[] = [
        { kind: "core" as const, z: corePt.z },
        ...nodePts.map((node): DrawItem => ({ kind: "node", z: node.z, node })),
      ].sort((a, b) => a.z - b.z);

      for (const item of drawList) {
        if (item.kind === "core") {
          const x = corePt.x;
          const y = corePt.y;
          const coreR = R * 0.215 * corePt.p;

          context.save();
          const corona = context.createRadialGradient(
            x,
            y,
            coreR * 0.15,
            x,
            y,
            coreR * 3.4,
          );
          corona.addColorStop(0, "rgba(56, 189, 248, 0.36)");
          corona.addColorStop(0.24, "rgba(22, 119, 255, 0.22)");
          corona.addColorStop(0.54, "rgba(79, 70, 229, 0.09)");
          corona.addColorStop(1, "rgba(0, 0, 0, 0)");
          context.fillStyle = corona;
          context.beginPath();
          context.arc(x, y, coreR * 3.4, 0, Math.PI * 2);
          context.fill();

          const drawGyro = (
            rad: number,
            tiltA: number,
            spinA: number,
            cA: string,
            cB: string,
            dash: number[] = [],
          ) => {
            context.save();
            context.translate(x, y);
            context.rotate(tiltA);
            context.scale(1, 0.38);
            const rg = context.createLinearGradient(-rad, 0, rad, 0);
            rg.addColorStop(0, cA);
            rg.addColorStop(0.5, cB);
            rg.addColorStop(1, cA);
            context.setLineDash(dash);
            context.strokeStyle = rg;
            context.lineWidth = dash.length ? 1.2 : 1.7;
            context.beginPath();
            context.arc(0, 0, rad, 0, Math.PI * 2);
            context.stroke();
            context.setLineDash([]);
            if (!dash.length) {
              context.fillStyle = "#FEF08A";
              context.shadowColor = "rgba(251, 191, 36, 0.9)";
              context.shadowBlur = 10;
              context.beginPath();
              context.arc(
                Math.cos(spinA) * rad,
                Math.sin(spinA) * rad,
                3.2,
                0,
                Math.PI * 2,
              );
              context.fill();
              context.shadowBlur = 0;
            }
            context.restore();
          };

          drawGyro(
            coreR * 1.92,
            0.12,
            phase,
            "rgba(148,197,255,0.14)",
            "rgba(186,230,253,0.42)",
            [2, 8],
          );
          drawGyro(
            coreR * 1.66,
            0.44 + Math.sin(phase) * 0.05,
            phase,
            "rgba(56,189,248,0.15)",
            "rgba(186,230,253,0.88)",
          );
          drawGyro(
            coreR * 1.4,
            -0.68 + Math.cos(phase) * 0.05,
            -phase + 1.2,
            "rgba(245,158,11,0.14)",
            "rgba(253,224,71,0.86)",
          );

          const sphereGrad = context.createRadialGradient(
            x,
            y,
            coreR * 0.05,
            x,
            y,
            coreR,
          );
          sphereGrad.addColorStop(0, "rgba(22, 119, 255, 0.34)");
          sphereGrad.addColorStop(0.52, "rgba(10, 24, 58, 0.84)");
          sphereGrad.addColorStop(0.86, "rgba(5, 11, 28, 0.94)");
          sphereGrad.addColorStop(1, "rgba(56, 189, 248, 0.42)");
          context.fillStyle = sphereGrad;
          context.beginPath();
          context.arc(x, y, coreR, 0, Math.PI * 2);
          context.fill();

          // Rotating 3D architectural meridian wireframe inside sphere
          context.save();
          context.beginPath();
          context.arc(x, y, coreR - 1, 0, Math.PI * 2);
          context.clip();
          context.strokeStyle = "rgba(125, 211, 252, 0.22)";
          context.lineWidth = 0.9;
          for (let m = 0; m < 4; m++) {
            const ma = (m / 4) * Math.PI + phase * 0.5;
            const rx = Math.abs(Math.cos(ma)) * coreR;
            context.beginPath();
            context.ellipse(x, y, Math.max(1.5, rx), coreR, 0, 0, Math.PI * 2);
            context.stroke();
          }
          context.beginPath();
          context.ellipse(x, y, coreR, coreR * 0.34, 0, 0, Math.PI * 2);
          context.stroke();
          context.restore();

          // Fresnel iridescent rim
          const rimGrad = context.createLinearGradient(
            x - coreR,
            y - coreR,
            x + coreR,
            y + coreR,
          );
          rimGrad.addColorStop(0, "rgba(186, 230, 253, 0.88)");
          rimGrad.addColorStop(0.5, "rgba(22, 119, 255, 0.45)");
          rimGrad.addColorStop(1, "rgba(251, 191, 36, 0.88)");
          context.strokeStyle = rimGrad;
          context.lineWidth = 1.5;
          context.beginPath();
          context.arc(x, y, coreR, 0, Math.PI * 2);
          context.stroke();

          // Anisotropic starlight cross-flare + faceted warm-gold 4-point brand spark
          const pulse = 1 + Math.sin(phase * 2) * 0.1;
          context.save();
          context.globalCompositeOperation = "lighter";
          const flareW = coreR * 1.15 * pulse;
          const fgH = context.createLinearGradient(
            x - flareW,
            y,
            x + flareW,
            y,
          );
          fgH.addColorStop(0, "rgba(253,224,71,0)");
          fgH.addColorStop(0.5, "rgba(254,249,195,0.65)");
          fgH.addColorStop(1, "rgba(253,224,71,0)");
          context.strokeStyle = fgH;
          context.lineWidth = 1.2;
          context.beginPath();
          context.moveTo(x - flareW, y);
          context.lineTo(x + flareW, y);
          context.stroke();

          const fgV = context.createLinearGradient(
            x,
            y - flareW,
            x,
            y + flareW,
          );
          fgV.addColorStop(0, "rgba(253,224,71,0)");
          fgV.addColorStop(0.5, "rgba(254,249,195,0.65)");
          fgV.addColorStop(1, "rgba(253,224,71,0)");
          context.strokeStyle = fgV;
          context.beginPath();
          context.moveTo(x, y - flareW);
          context.lineTo(x, y + flareW);
          context.stroke();
          context.restore();

          const rOut = coreR * 0.44 * pulse;
          const rIn = coreR * 0.11 * pulse;
          context.beginPath();
          for (let i = 0; i < 8; i++) {
            const a = (i * Math.PI) / 4 - Math.PI / 2;
            const rr = i % 2 === 0 ? rOut : rIn;
            const sx = x + Math.cos(a) * rr;
            const sy = y + Math.sin(a) * rr;
            if (i === 0) context.moveTo(sx, sy);
            else context.lineTo(sx, sy);
          }
          context.closePath();
          const sg = context.createLinearGradient(
            x - rOut,
            y - rOut,
            x + rOut,
            y + rOut,
          );
          sg.addColorStop(0, "#FFFFFF");
          sg.addColorStop(0.45, "#FDE047");
          sg.addColorStop(1, "#F59E0B");
          context.fillStyle = sg;
          context.shadowColor = "rgba(251, 191, 36, 0.9)";
          context.shadowBlur = 18;
          context.fill();
          context.shadowBlur = 0;

          context.font =
            '600 11.5px -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif';
          context.fillStyle = "rgba(224, 242, 254, 0.92)";
          context.textAlign = "center";
          context.fillText(labels.core, x, y + coreR + 20);
          context.restore();
        } else {
          const n = item.node;
          const pr = (19.5 + n.glow * 3.2) * n.p;
          context.save();
          const haloR = pr * (2.3 + n.glow * 1.1);
          const hg = context.createRadialGradient(
            n.x,
            n.y,
            pr * 0.3,
            n.x,
            n.y,
            haloR,
          );
          hg.addColorStop(0, n.color + (n.glow > 0.4 ? "55" : "2A"));
          hg.addColorStop(0.55, n.color + "14");
          hg.addColorStop(1, "rgba(0, 0, 0, 0)");
          context.fillStyle = hg;
          context.beginPath();
          context.arc(n.x, n.y, haloR, 0, Math.PI * 2);
          context.fill();

          // Orbiting micro-satellite
          const satA = phase * 2 + n.idx * 1.1;
          context.strokeStyle = n.color + "38";
          context.lineWidth = 0.8;
          context.beginPath();
          context.ellipse(n.x, n.y, pr * 1.48, pr * 0.56, 0, 0, Math.PI * 2);
          context.stroke();
          context.fillStyle = n.color;
          context.beginPath();
          context.arc(
            n.x + Math.cos(satA) * pr * 1.48,
            n.y + Math.sin(satA) * pr * 0.56,
            2.2 * n.p,
            0,
            Math.PI * 2,
          );
          context.fill();

          // Frosted obsidian glass planet
          const pg = context.createRadialGradient(
            n.x - pr * 0.32,
            n.y - pr * 0.35,
            pr * 0.08,
            n.x,
            n.y,
            pr,
          );
          pg.addColorStop(0, "#1E2942");
          pg.addColorStop(0.65, "#0B1122");
          pg.addColorStop(1, "#050812");
          context.fillStyle = pg;
          context.beginPath();
          context.arc(n.x, n.y, pr, 0, Math.PI * 2);
          context.fill();

          context.strokeStyle = n.glow > 0.35 ? n.color : n.color + "88";
          context.lineWidth = 1.2 + n.glow * 0.9;
          context.stroke();

          drawNodeIcon(
            context,
            n.icon,
            n.x,
            n.y,
            pr * 0.92,
            n.glow > 0.35 ? "#FFFFFF" : n.color,
          );

          context.font = `600 ${Math.round(12 * n.p)}px -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif`;
          context.textAlign = "center";
          context.fillStyle =
            n.glow > 0.35 ? "#FFFFFF" : "rgba(226, 232, 240, 0.84)";
          context.shadowColor = "rgba(3, 6, 14, 0.95)";
          context.shadowBlur = 8;
          context.fillText(n.label, n.x, n.y + pr + 17 * n.p);
          context.shadowBlur = 0;
          context.restore();
        }
      }

      if (!reducedMotion && !document.hidden) {
        rafId = window.requestAnimationFrame(drawFrame);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      targetMx = px / rect.width - 0.5;
      targetMy = py / rect.height - 0.5;
      let hit = -1;
      for (const n of projectedNodes) {
        if (Math.hypot(px - n.x, py - n.y) < 34) {
          hit = n.idx;
          break;
        }
      }
      hoveredIdx = hit;
    };

    const onPointerLeave = () => {
      targetMx = 0;
      targetMy = 0;
      hoveredIdx = -1;
    };

    const onVisibilityChange = () => {
      if (!document.hidden && !reducedMotion) {
        window.cancelAnimationFrame(rafId);
        rafId = window.requestAnimationFrame(drawFrame);
      }
    };

    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerleave", onPointerLeave);
    document.addEventListener("visibilitychange", onVisibilityChange);

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => {
        syncCanvasSize();
        if (reducedMotion) drawFrame(performance.now());
      });
      ro.observe(canvas);
    }

    rafId = window.requestAnimationFrame(drawFrame);

    return () => {
      window.cancelAnimationFrame(rafId);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerleave", onPointerLeave);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      ro?.disconnect();
    };
  }, [labels]);

  return (
    <canvas
      ref={canvasRef}
      className={className}
      aria-hidden="true"
      data-testid="zeron-site-galaxy"
    />
  );
}
