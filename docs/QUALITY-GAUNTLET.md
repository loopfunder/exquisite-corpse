# Rung 2/3 Visual Quality Gauntlet — The Infinite Exquisite Corpse

Every new chamber (`p001` through `p030`) must pass both `desk-check` (including at least 2 embedded PBR textures) and the two-pass **Visual Quality Gauntlet** before submission:

1. **Realistic, Non-Pastel Architectural Materials (Hard Requirement):**
   - **Never use flat untextured colors or pastel/toy palettes** (no pastel mint, baby blue, candy pink, lavender, or chalky unweathered white plaster).
   - Build with **balanced, realistic palettes**: weathered dark basalt or slate (`#383b40`), warm sandstone or limestone (`#9a8f7d`), aged bronze and oxidized copper (`#6e5034` / `#3f5e53`), oiled oak or walnut (`#5a3d24`), kiln-fired terracotta (`#7e412e`), and tinted architectural glass (`#1e2e38`).
   - Embed **Cycles-baked PBR textures** (`BaseColor` with ambient-occlusion grime in recesses and material variation, `Roughness` contrasting matte masonry `>= 0.65` against metal/glass `<= 0.30`, and `Normal` relief — zero external URIs).
2. **Real Architectural Craft & Proportions:**
   - Model self-contained architectural chambers inside the `29 × 29 m` (`X, Z in [-14.5, +14.5] m`) footprint and `6–65 m` height envelope with grounded thresholds (`Y = 0.0 m`), recessed portal arches, ribbed vaults, stairs, railings, and layered surface detail so the unbroken camera flythrough glides seamlessly from one chamber to the next.
3. **Pass 1 — Build & 4-View Cycles Lookdev:**
   - Run `node tools/gauntlet-render.mjs parts/<id>` and `node tools/gauntlet-rubric.mjs parts/<id>` (target `>= 85/100`).
   - Inspect the 4-view Cycles renders (`golden_hour` preset, `AgX`).
4. **Critique & Pass 2 — Refine Before Submitting:**
   - Check all four views for floating parts, backward faces, chalky/pastel materials, plastic sheen, or blocky silhouettes.
   - Fix every flaw, deepen material weathering and contrast, re-render all four views, and confirm `node tools/desk-check/local.mjs parts/<id>` prints `ACCEPTED` before submitting.
