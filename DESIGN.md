---
name: Mnemo Clean Minimal
colors:
  background: "#ffffff"
  sidebar: "#f7f7f5"
  ink: "#1a1a1a"
  muted: "#6b6b6b"
  faint: "#9a9a9a"
  line: "#e6e6e3"
  hover: "#efefed"
  selected: "#ececea"
  primary: "#5e6ad2"
  primary-hover: "#4f5ac4"
  danger: "#d64545"
  ok: "#2f9e6e"
  warn: "#d9930d"
typography:
  headline: {fontFamily: Inter, fontSize: 15px, fontWeight: "600", lineHeight: 22px}
  body: {fontFamily: Inter, fontSize: 15px, fontWeight: "400", lineHeight: 26px}
  label: {fontFamily: Inter, fontSize: 12px, fontWeight: "400", lineHeight: 16px}
rounded: {sm: 8px, DEFAULT: 10px, lg: 12px, xl: 14px}
spacing: {unit: 4px, sidebar-width: 240px, content-max: 720px, page-padding: 28px}
components:
  sidebar: {backgroundColor: "{colors.sidebar}", borderRight: "1px solid {colors.line}"}
  bot-item: {rounded: "{rounded.sm}", padding: "9px 10px", minHeight: 48px}
  bot-item-selected: {backgroundColor: "{colors.selected}"}
  user-bubble: {backgroundColor: "{colors.sidebar}", border: "1px solid {colors.line}", rounded: "{rounded.lg}", padding: "9px 14px"}
  button-primary: {backgroundColor: "{colors.primary}", textColor: "#ffffff", rounded: "{rounded.DEFAULT}", height: 44px, padding: "0 20px"}
  input-field: {backgroundColor: "#ffffff", border: "1px solid {colors.line}", rounded: "{rounded.DEFAULT}", height: 44px, padding: "0 16px"}
  modal-card: {backgroundColor: "#ffffff", border: "1px solid {colors.line}", rounded: "{rounded.xl}", padding: 24px}
---

## 来源
格式按 Google DESIGN.md 官方规范（https://github.com/google-labs-code/design.md/blob/main/docs/spec.md）；
视觉方向为 Linear / Notion 式克制极简（用户 2026-12-26 否决大气玻璃版后改定）。

## 原则
- 白底主区 + 浅灰侧边栏（#f7f7f5），分区靠 1px 细边框（#e6e6e3），不用渐变、不用毛玻璃、不用大阴影（仅弹窗/提醒一层轻阴影）。
- 一个主色 #5e6ad2，只用于发送/批准按钮与焦点环；bot 头像色是身份标识，不算界面配色。状态色（绿/黄/红）只出现在状态点。
- 大留白：对话列最大宽 720px 居中，bot 回复不套气泡（纯文本排版），只有用户消息有浅灰气泡。
- 排版克制：正文 15px/行高 1.7，标题 15px 半粗，辅助文字 12px 灰；圆角 8–14px，不用胶囊形。
- 无障碍：焦点环可见（主色 2px）、点击热区 ≥44px、状态不只靠颜色（带文字标签）、prefers-reduced-motion 关动画。
- 响应式：640px 以下侧边栏收为 68px 图标栏。
