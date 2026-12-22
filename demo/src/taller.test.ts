import { fileURLToPath } from 'node:url';
import { beforeAll, expect, test } from 'vitest';
import { abrirTaller, type Taller } from './taller';

let t: Taller;
beforeAll(async () => { t = await abrirTaller(fileURLToPath(new URL('../node_modules/pyodide/', import.meta.url))); }, 60_000);

test('el Python del procesador corre en la página', () => {
  t.enviarMuestra('buena');
  expect(t.atender(3, true)?.murio).toBe(true);
  expect(t.atender(0, false)).toMatchObject({ intento: 2, murio: false });
  expect(t.estado().registros[0]).toMatchObject({ estado: 'aceptado', tipo: 'cfdi' });
});

test('cada muestra termina como dice su nota', () => {
  const fin = Object.fromEntries(t.muestras.map((m) => { t.enviarMuestra(m.clave); t.atender(0, false); return [m.clave, t.estado().registros[0].estado]; }));
  expect(fin).toEqual({ buena: 'duplicado', folio: 'rechazado', total: 'rechazado', cortada: 'rechazado', bomba: 'rechazado', pdf: 'aceptado' });
});

test('acepta un archivo de la computadora', () => {
  t.enviarArchivo('nota.txt', new TextEncoder().encode('hola'));
  t.atender(0, false);
  expect(t.estado().registros[0].mensaje).toContain('No es una factura');
});

test('la tormenta no pierde ni repite', () => {
  expect(t.tormenta(60, 7)).toMatchObject({ enviados: 60, perdidos: 0, repetidos: 0, huerfanos: 0 });
});
