import { createReadStream } from 'node:fs';
import { readdir, realpath, stat } from 'node:fs/promises';
import { dirname, join, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';

// Match the Python server in dev/preview: discover and serve source OBJ files,
// rather than duplicate them in the small checked-in browser bundle.
const modelDirectory = fileURLToPath(new URL('./assets-obj/', import.meta.url));
function modelManifest() {
  const middleware = async (req, res, next) => {
    const path = (req.url || '').split('?')[0].replace(/^\/upgrade(?=\/)/, '');
    try {
      if (path === '/models.json') {
        const entries = await readdir(modelDirectory, { withFileTypes: true });
        const models = entries.filter(entry => entry.isFile() && /\.obj$/i.test(entry.name))
          .map(entry => entry.name).sort();
        res.statusCode = 200;
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        res.end(JSON.stringify({ models }));
        return;
      }
      if (!path.startsWith('/assets-obj/')) return next();
      const name = decodeURIComponent(path.slice('/assets-obj/'.length));
      if (!name || name.includes('/') || name.includes('\\') || !/\.obj$/i.test(name)) {
        res.statusCode = 404; res.end(); return;
      }
      const root = await realpath(modelDirectory);
      const file = await realpath(join(root, name));
      if (dirname(file) !== root && !file.startsWith(root + sep)) {
        res.statusCode = 404; res.end(); return;
      }
      const info = await stat(file);
      if (!info.isFile()) { res.statusCode = 404; res.end(); return; }
      res.statusCode = 200;
      res.setHeader('Content-Type', 'text/plain; charset=utf-8');
      res.setHeader('Content-Length', info.size);
      if (req.method === 'HEAD') res.end();
      else createReadStream(file).on('error', next).pipe(res);
    } catch (err) {
      if (err.code === 'ENOENT' || err instanceof URIError) { res.statusCode = 404; res.end(); }
      else next(err);
    }
  };
  return {
    name: 'upgrade-model-manifest',
    configureServer(server) { server.middlewares.use(middleware); },
    configurePreviewServer(server) { server.middlewares.use(middleware); }
  };
}
export default defineConfig({
  base: '/upgrade/',
  plugins: [modelManifest()],
  build: { outDir: 'built', emptyOutDir: true },
  server: { host: '0.0.0.0', allowedHosts: ['.e2b.app'] },
  preview: { host: '0.0.0.0', allowedHosts: ['.e2b.app'] }
});
