# JARVIS Project Cockpit — design standard

Research: Nielsen Norman Group [Interaction Cost](https://www.nngroup.com/articles/interaction-cost-definition/), [Progressive Disclosure](https://www.nngroup.com/articles/progressive-disclosure/), [Reduce Cognitive Load in Forms](https://www.nngroup.com/articles/4-principles-reduce-cognitive-load/); IBM [Carbon forms](https://www.carbondesignsystem.com/building-blocks/core/patterns/forms); W3C [WCAG 2.2](https://www.w3.org/TR/WCAG22/) (target size, contrast, keyboard focus). Design interpretation: optimize the whole task, not solely number of clicks. Use larger interactive targets (44–48 CSS px for core controls) and accessible focus, predictable navigation, inline error/status, and reveal secondary details when needed. This is not a claim of complete WCAG conformance.

## Interaction model
- Portfolio: compact title, collapsible Focus/Waiting rows with counts, searchable cards. Entire card opens project (except real controls and links); keyboard Enter/Space or open button. Controls and secondary links are grouped in details.
- Project: full-screen cockpit, fixed left navigation with eight sections, independently scrolling central evidence and persistent JARVIS chat with draft retained across sections and reopening during current page session. No external navigation for local decisions, waiting, settings, storyboard or included source previews. Close to portfolio; chat can be collapsed for a wide canvas.
- First screen: next action and blocker, confirmed metadata and evidence counts. Color indicates meaning and status, never authority or completion by itself.
- Original sources are explicitly marked; a local snapshot is not an editable native document. Missing data stays unknown. Do not invent metrics. Model answers and local drafts never imply approval or external changes.
- Ask JARVIS about the selected section with a single click; draft is visible and sent only when user presses Send. A submitted request retains its project scope. Future inline artifact proposals must show exact change, source and approval status.
- Desktop typography 14–16px body, 20–35px section/heading; dark layered graphite, cyan action and amber only for attention; no decorative animation in workspace. Mobile horizontal section rail, split workspace/chat, chat can be collapsed. Support reduced motion.

## Acceptance
1. Portfolio → any project: one click anywhere in noninteractive card content; keyboard works.
2. All eight sections while chat and unsent draft stay available; no URL change. No source write on navigation.
3. Overview shows next action, blocker and key metadata at 1280×800; large controls and clear focus.
4. Waiting collapse opens/closes with count; configuration and project-specific decisions stay within project. Decisions remain explicit.
5. Slides and diagrams fit central pane, selectable/fullscreen; keyboard focus visible. Verify at desktop and phone size.
6. Existing original links, personal preferences, checklist, history and storyboard preserved.
7. No external service changes or extra token spend for UX-only work.
