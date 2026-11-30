// 1. Register non-CSS custom boot side-effects before React renders
import "@custom/boot";
// 2. Execute untouched upstream entrypoint (imports App -> theme-vars.css, layout.css, etc.)
import "@upstream/main.tsx";
// 3. CRITICAL: Import custom override CSS AFTER @upstream/main.tsx so Rollup/Vite
//    emits it LATER than theme-vars.css & layout.css in the final CSS bundle!
import "@custom/styles/custom-tokens.css";
