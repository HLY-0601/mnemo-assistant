---
name: Mnemo Atmospheric Glass
colors:
  background: "#0b1326"
  on-background: "#dae2fd"
  on-surface-variant: "#c4c7c8"
  primary: "#ffffff"
  on-primary: "#2f3131"
  secondary: "#adc9eb"
  error: "#ffb4ab"
  gradient-deep: "#1E3A8A"
  gradient-vivid: "#7E22CE"
  gradient-soft: "#DB2777"
typography:
  headline-md: {fontFamily: Inter, fontSize: 24px, fontWeight: "500", lineHeight: 32px}
  body-md: {fontFamily: Inter, fontSize: 16px, fontWeight: "400", lineHeight: 24px}
  label-sm: {fontFamily: Inter, fontSize: 12px, fontWeight: "600", lineHeight: 16px, letterSpacing: 0.05em}
rounded: {sm: 0.25rem, DEFAULT: 0.5rem, md: 0.75rem, lg: 1rem, xl: 1.5rem, full: 9999px}
spacing: {unit: 8px, container-padding: 24px, card-gap: 16px, glass-padding: 20px}
components:
  glass-card-standard: {backgroundColor: "rgba(255,255,255,0.1)", rounded: "{rounded.lg}", padding: "{spacing.glass-padding}"}
  glass-card-elevated: {backgroundColor: "rgba(255,255,255,0.2)", rounded: "{rounded.xl}", padding: "{spacing.glass-padding}"}
  button-primary: {backgroundColor: "{colors.primary}", textColor: "{colors.on-primary}", rounded: "{rounded.xl}", height: 48px, padding: "0 24px"}
  input-field: {backgroundColor: "rgba(255,255,255,0.1)", rounded: "{rounded.xl}", height: 48px, padding: 20px}
---

## 来源
按 Google DESIGN.md 官方规范格式（https://github.com/google-labs-code/design.md/blob/main/docs/spec.md），
令牌取自 Atmospheric Glass 模板（https://github.com/google-labs-code/design.md/blob/main/examples/atmospheric-glass/DESIGN.md）。

## 原则
- 背景多色渐变（深蓝 #1E3A8A、紫 #7E22CE、粉 #DB2777）提供能量，界面是毛玻璃透镜。
- 玻璃层：标准 blur(20px)+白 0.1 透明；弹窗 blur(40px)+白 0.2。1px 白 0.2 边框，软阴影 0 8px 32px rgba(0,0,0,0.1)。
- 文字白或银 #E2E8F0 保对比度；毛玻璃上字重升一档。
- 8px 网格，外边距 24px+ 留白；卡片圆角 1rem，按钮/输入 1.5rem。
- 无障碍：焦点环可见、点击热区 ≥44px、状态不只靠颜色（带文字标签）。
