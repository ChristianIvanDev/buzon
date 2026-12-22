/** Carga Python y le entrega los mismos archivos del procesador. */
import { loadPyodide } from 'pyodide';

const paquete = import.meta.glob(['../../buzon/{__init__,lectura,flujo}.py'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const apoyo = import.meta.glob(['../python/*.py', '../../pruebas/ejemplos.py'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

export type Accion = 'leer' | 'copiar' | 'guardar' | 'destino' | 'quitar' | 'borrar';
export interface Paso { accion: Accion; texto: string; fin: string }
export interface Intento { entrada: string; nombre: string; intento: number; pasos: Paso[]; murio: boolean }
export interface Registro { entrada: string; nombre: string; estado: 'aceptado' | 'rechazado' | 'duplicado'; tipo: string; mensaje: string; detalle: string; destino: string; datos: Record<string, string> }
export interface Estado {
  registros: Registro[];
  en_cola: { entrada: string; intentos: number }[];
  en_revision: string[];
  archivos: { entrada: number; aceptados: number; rechazados: number };
}
export interface Muestra { clave: string; nombre: string; nota: string }
export interface Cuenta { enviados: number; muertes: number; aceptados: number; duplicados: number; rechazados: number; perdidos: number; repetidos: number; huerfanos: number }

export interface Taller {
  muestras: Muestra[];
  enviarMuestra(clave: string): string;
  enviarArchivo(nombre: string, contenido: Uint8Array): string;
  atender(muereEn: number, despues: boolean): Intento | null;
  devolver(): number;
  estado(): Estado;
  tormenta(cuantos: number, semilla: number): Cuenta;
}

export async function abrirTaller(indexURL: string): Promise<Taller> {
  const py = await loadPyodide({ indexURL });
  const poner = (archivos: Record<string, string>, carpeta: string) => {
    py.FS.mkdirTree(carpeta);
    for (const [ruta, texto] of Object.entries(archivos)) py.FS.writeFile(`${carpeta}/${ruta.split('/').pop()}`, texto);
  };
  poner(paquete, '/app/buzon');
  poner(apoyo, '/app');
  py.runPython("import sys; sys.path.insert(0, '/app')");
  const puente = py.pyimport('puente');
  const taller = puente.Taller();
  return {
    muestras: JSON.parse(puente.muestras()),
    enviarMuestra: (clave) => taller.enviar_muestra(clave),
    enviarArchivo: (nombre, contenido) => taller.enviar(nombre, contenido),
    atender: (en, despues) => JSON.parse(taller.atender(en, despues)),
    devolver: () => taller.devolver(),
    estado: () => JSON.parse(taller.estado()),
    tormenta: (cuantos, semilla) => JSON.parse(puente.tormenta(cuantos, semilla)),
  };
}
