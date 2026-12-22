// Deja el intérprete de Python (Pyodide) junto a la página: nada se pide a otro servidor.
import { copyFileSync, mkdirSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const de = fileURLToPath(new URL('../node_modules/pyodide/', import.meta.url));
const a = fileURLToPath(new URL('../public/pyodide/', import.meta.url));
mkdirSync(a, { recursive: true });
for (const f of readdirSync(de)) if (/^(pyodide\.asm\.|python_stdlib\.zip$|pyodide-lock\.json$)/.test(f)) copyFileSync(de + f, a + f);
