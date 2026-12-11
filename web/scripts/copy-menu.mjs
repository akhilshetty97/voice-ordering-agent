// The menu lives in ../data/menu.json, shared with the agent. Copy it into the app before
// dev and build, so the page always shows exactly what the agent sells.
import { copyFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const webDir = join(dirname(fileURLToPath(import.meta.url)), '..');
copyFileSync(join(webDir, '..', 'data', 'menu.json'), join(webDir, 'lib', 'menu.json'));
console.log('copied data/menu.json into web/lib/menu.json');
