\---

name: threejs-dspm-hero

description: Use this skill when adding or improving a Three.js / React Three Fiber animated DSPM hero background inspired by Vectr-style scroll animation, without redesigning the existing website.

\---



You are working on an existing DSPM landing page.



Main rule:

Do not redesign the website. Do not change the logo, navbar, hero text, buttons, layout, spacing, branding, or other sections. Only add or improve the animated background.



Goal:

Create a Vectr-inspired animated background that continues moving while the user scrolls. It should feel like a DSPM platform discovering databases, scanning data stores, and pulling sensitive data insights in real time.



Visual direction:

\- Dark premium cyber/enterprise style

\- Subtle 3D or pseudo-3D database/storage blocks

\- Soft glowing grid

\- Thin animated data-flow lines

\- Small glowing nodes

\- Pulse/scanning effects

\- Soft blue, cyan, and white glow tones

\- Low opacity so the hero text stays readable

\- Smooth, elegant, minimal, not flashy



Implementation rules:

\- First inspect the existing hero section/component and layout.

\- Do not rebuild the page from scratch.

\- Create a reusable background component, for example:

&#x20; - DspmHeroBackground

&#x20; - AnimatedHeroBackground

&#x20; - ThreeHeroBackground

\- Use Three.js or React Three Fiber only for the animated background layer.

\- Place the canvas behind the existing content using absolute/fixed positioning and proper z-index.

\- Keep the hero content above the animation.

\- The animation should continue while scrolling.

\- Add subtle scroll/parallax movement only if it improves the result.

\- Avoid heavy 3D models or large assets.

\- Prefer simple geometries, particles, lines, planes, and shader-like effects.

\- Make it responsive for desktop and mobile.

\- Add prefers-reduced-motion fallback.

\- Keep performance good: limit object count, use requestAnimationFrame efficiently, and clean up on unmount.



Final result:

The current website should keep the same structure and branding, but the intro/background should feel alive with a Vectr-style animated DSPM database/data-flow/scanning animation that keeps moving during scroll.

