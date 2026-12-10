import {readFileSync, readdirSync} from 'node:fs';
import {join} from 'node:path';
import {build} from 'vite';

const root = process.argv[2];
await build({
  root,
  logLevel: 'warn',
  plugins: [{
    name: 'bundled-library-notices',
    generateBundle(_options, output) {
      const packages = new Set();
      for (const chunk of Object.values(output)) {
        if (chunk.type !== 'chunk') continue;
        for (const id of Object.keys(chunk.modules)) {
          const file = id.replaceAll('\\', '/').replace(/^\0/, '');
          const segment = '/node_modules/';
          const offset = file.lastIndexOf(segment);
          if (offset < 0) continue;
          const start = offset + segment.length;
          const parts = file.slice(start).split('/');
          packages.add(file.slice(0, start) + parts.slice(0, parts[0].startsWith('@') ? 2 : 1).join('/'));
        }
      }
      const notices = [];
      for (const dir of [...packages].sort()) {
        const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'));
        const files = readdirSync(dir, {withFileTypes: true}).filter(entry =>
          entry.isFile() && /^(licen[cs]e|copying|notice)([.-]|$)/i.test(entry.name));
        if (!files.length) throw new Error('Missing bundled license for ' + pkg.name);
        for (const file of files) {
          notices.push(pkg.name + ' ' + pkg.version + ' · ' + file.name + '\n' + readFileSync(join(dir, file.name), 'utf8'));
        }
      }
      this.emitFile({type: 'asset', fileName: 'assets/third-party-licenses.txt', source: notices.sort().join('\n\n')});
    },
  }],
});
