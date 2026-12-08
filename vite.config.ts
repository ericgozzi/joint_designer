// Builds the Joint Designer's two frontends into the Python package, each a plugin.js
// (+ plugin.css) that ships in the wheel:
//   vite build                  -> src/compas_threejs_joints/static/joint/     (JointDesigner)
//   vite build --mode fastener  -> src/compas_threejs_joints/static/fastener/  (FastenerDesigner)
// "vue", "three" and the viewer API stay imports: the viewer page provides them.
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

const ENTRIES: Record<string, { entry: string; outDir: string }> = {
  joint: { entry: "frontend/index.ts", outDir: "src/compas_threejs_joints/static/joint" },
  fastener: { entry: "frontend/fastener/index.ts", outDir: "src/compas_threejs_joints/static/fastener" },
};

export default defineConfig(({ mode }) => {
  const { entry, outDir } = ENTRIES[mode === "fastener" ? "fastener" : "joint"];
  return {
    plugins: [vue(), tailwindcss()],
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    build: {
      outDir: path.resolve(import.meta.dirname, outDir),
      emptyOutDir: true,
      lib: {
        entry: path.resolve(import.meta.dirname, entry),
        formats: ["es"],
        fileName: () => "plugin.js",
        cssFileName: "plugin",
      },
      rollupOptions: {
        external: ["vue", "three", "@compas-dev/compas-threejs-ts"],
      },
    },
  };
});
