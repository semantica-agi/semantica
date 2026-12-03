/**
 * demoTheme —— semantica_admin_ux(1).html demo 的设计令牌与共享小组件。
 * 三层管理端(元层/类型层/实例层)统一用这套;令牌化内层组件走 .demo-skin
 * CSS 覆盖(App.tsx),本文件供内联样式组件(MetaLayer/InstanceAdminDrawer)用。
 */
import type { CSSProperties } from "react";

export const demo = {
  pageBg: "#e0edff",
  surface: "#ffffff",
  border: "#dcecff",
  borderStrong: "#cfe2ff",
  text: "#19375b",
  textStrong: "#11294e",
  title: "#0c2044",
  muted: "#6780a5",
  dim: "#8296b8",
  accent: "#0672ff",
  accentHover: "#075de2",
  accentSoft: "#e9f3ff",
  accentBorder: "#8fc0ff",
  green: "#0e7c66",
  red: "#d92d3f",
  redSoft: "#fff1f0",
  redBorder: "#f3c2c8",
  panelBg: "#f7faff",
  stripBg: "#f4f8fd",
} as const;

export const section: CSSProperties = {
  border: `1px solid ${demo.border}`,
  borderRadius: 10,
  background: demo.surface,
  padding: 11,
};

export const btnBase: CSSProperties = {
  background: demo.surface,
  color: "#163d75",
  border: `1px solid ${demo.borderStrong}`,
  borderRadius: 4,
  padding: "7px 12px",
  cursor: "pointer",
  fontSize: 12,
};

export const btnPrimary: CSSProperties = {
  ...btnBase,
  background: demo.accent,
  borderColor: demo.accent,
  color: "#fff",
  fontWeight: 700,
};

export const btnGhost: CSSProperties = {
  ...btnBase,
};

export const btnDanger: CSSProperties = {
  ...btnBase,
  color: demo.red,
  borderColor: demo.redBorder,
};

export const rtab = (on: boolean): CSSProperties => ({
  border: `1px solid ${on ? demo.accent : demo.borderStrong}`,
  background: on ? demo.accentSoft : demo.stripBg,
  color: on ? demo.accent : demo.muted,
  borderRadius: 7,
  padding: "4px 13px",
  fontSize: 11.5,
  cursor: "pointer",
  fontWeight: 700,
});

export const mutedText: CSSProperties = {
  fontSize: 11.5,
  color: demo.muted,
  lineHeight: 1.7,
};

export const kvGrid: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "78px 1fr",
  gap: "5px 8px",
  fontSize: 11.5,
  marginTop: 8,
};

export const defBox: CSSProperties = {
  marginTop: 10,
  padding: 9,
  borderLeft: `3px solid ${demo.accent}`,
  background: demo.accentSoft,
  fontSize: 11.5,
  lineHeight: 1.75,
  color: "#33507e",
};

export const edgeLine: CSSProperties = {
  padding: "5px 8px",
  border: `1px solid ${demo.borderStrong}`,
  borderRadius: 7,
  marginTop: 4,
  cursor: "pointer",
  fontSize: 11,
  color: "#33507e",
  background: demo.panelBg,
  display: "flex",
  alignItems: "center",
  gap: 6,
};

export const logItem: CSSProperties = {
  border: `1px solid ${demo.border}`,
  borderRadius: 8,
  padding: "6px 9px",
  fontSize: 11,
  background: demo.panelBg,
  marginBottom: 5,
};

export const dot = (color: string): CSSProperties => ({
  width: 9,
  height: 9,
  borderRadius: "50%",
  flexShrink: 0,
  display: "inline-block",
  background: color,
});

export type StoryStep = "meta" | "types" | "instances";

/** demo 的 storybar:元层 定义种类 → 类型层 建词条 → 实例层 落真实数据 · 当前在 X */
export function StoryBar({ current }: { current: StoryStep }) {
  const steps: Array<{ key: StoryStep; label: string }> = [
    { key: "meta", label: "元层 定义种类" },
    { key: "types", label: "类型层 建词条" },
    { key: "instances", label: "实例层 落真实数据" },
  ];
  const curLabel = steps.find((s) => s.key === current)?.label ?? "";
  const bar: CSSProperties = {
    height: 30,
    borderBottom: `1px solid ${demo.border}`,
    background: demo.stripBg,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    gap: 10,
    fontSize: 12,
    color: demo.dim,
    flexShrink: 0,
  };
  const stepStyle = (on: boolean): CSSProperties => ({
    color: on ? demo.accent : demo.muted,
    fontWeight: on ? 700 : 600,
  });
  return (
    <div style={bar}>
      {steps.map((s, i) => (
        <span key={s.key} style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {i > 0 && <span style={{ color: "#b4c8ea" }}>→</span>}
          <b style={stepStyle(current === s.key)}>{s.label}</b>
        </span>
      ))}
      <span style={{ color: demo.dim }}>· 当前在 <b style={{ color: demo.accent, fontWeight: 700 }}>{curLabel.split(" ")[0]}</b></span>
    </div>
  );
}
