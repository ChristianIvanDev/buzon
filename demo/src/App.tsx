import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { Aviso, abrirDescargo } from './Aviso';
import { abrirTaller, type Cuenta, type Estado, type Intento, type Registro, type Taller } from './taller';

const REPO = 'https://github.com/ChristianIvanDev/buzon';
const MAXIMO = 5 * 1024 * 1024;
const INTENTOS = 5;

const ETAPAS = [
  { nombre: 'Leer', donde: 'S3' },
  { nombre: 'Copiar', donde: 'S3' },
  { nombre: 'Anotar', donde: 'DynamoDB' },
  { nombre: 'Borrar', donde: 'S3' },
];
/** Los cinco lugares donde puede morir: antes de empezar y después de cada etapa. */
const CORTES = [
  { en: 1, despues: false, texto: 'antes de leer' },
  { en: 1, despues: true, texto: 'después de leer' },
  { en: 2, despues: true, texto: 'después de copiar' },
  { en: 3, despues: true, texto: 'después de anotar' },
  { en: 4, despues: true, texto: 'después de borrar' },
];
const SELLO = { aceptado: 'Aceptado', rechazado: 'Rechazado', duplicado: 'Ya lo tenía' };

const pausa = (ms: number) => new Promise((r) => setTimeout(r, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : ms));

export function App() {
  const [taller, setTaller] = useState<Taller | null>(null);
  const [falla, setFalla] = useState('');
  const [estado, setEstado] = useState<Estado | null>(null);
  const [corte, setCorte] = useState<number | null>(3);
  const [caido, setCaido] = useState(false);
  const [intentos, setIntentos] = useState<Intento[]>([]);
  const [sinS3, setSinS3] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const [aviso, setAviso] = useState('');
  const [cuenta, setCuenta] = useState<Cuenta | null>(null);
  const semilla = useRef(1);

  useEffect(() => {
    let vivo = true;
    abrirTaller(new URL('pyodide/', document.baseURI).href)
      .then((t) => { if (vivo) { setTaller(t); setEstado(t.estado()); } })
      .catch((e: Error) => vivo && setFalla(e.message));
    return () => { vivo = false; };
  }, []);

  /** Atiende la cola hasta vaciarla, un intento a la vez. El corte elegido solo ocurre en el primero. */
  const atender = async (t: Taller, falloFijo: boolean, elegido: number | null) => {
    setOcupado(true);
    setSinS3(falloFijo);
    setIntentos([]);
    setEstado(t.estado());
    let primero = true;
    for (;;) {
      const c = falloFijo ? CORTES[0] : primero && elegido !== null ? CORTES[elegido] : null;
      const intento = t.atender(c?.en ?? 0, c?.despues ?? false);
      primero = false;
      if (!intento) break;
      for (let n = 1; n <= intento.pasos.length; n++) {
        setIntentos((previos) => [...previos.filter((i) => i.intento !== intento.intento), { ...intento, murio: intento.murio && n === intento.pasos.length, pasos: intento.pasos.slice(0, n) }]);
        await pausa(falloFijo ? 160 : 240);
      }
      setEstado(t.estado());
      if (intento.murio) await pausa(420);
    }
    setEstado(t.estado());
    setOcupado(false);
  };

  const mandar = async (enviar: (t: Taller) => void) => {
    if (!taller || ocupado) return;
    setAviso('');
    enviar(taller);
    await atender(taller, caido, corte);
  };

  const elegirArchivo = async (e: ChangeEvent<HTMLInputElement>) => {
    const archivo = e.target.files?.[0];
    e.target.value = '';
    if (!archivo) return;
    // El tope es de 5 MB: con un byte de más basta para que el procesador lo rechace.
    const contenido = new Uint8Array(await archivo.slice(0, MAXIMO + 1).arrayBuffer());
    await mandar((t) => t.enviarArchivo(archivo.name, contenido));
  };

  const devolver = async () => {
    if (!taller || ocupado) return;
    setCaido(false);
    setCorte(null);
    const n = taller.devolver();
    setAviso(n === 1 ? 'El documento volvió a la cola.' : `${n} documentos volvieron a la cola.`);
    await atender(taller, false, null);
  };

  const listo = !!taller && !ocupado;
  const ultimo = intentos.at(-1);
  const revision = estado?.en_revision.length ?? 0;

  return (
    <div className="app">
      <header className="cabecera">
        <a className="marca" href="./"><img src="favicon.svg" alt="" width="32" height="32" />Buzón</a>
        <a className="boton" href={REPO} target="_blank" rel="noopener">Ver el código</a>
      </header>

      <main>
        <section className="entrada">
          <h1><span>Mata el proceso a la mitad.</span> <span>El documento llega igual.</span></h1>
          <p>Buzón recibe facturas y documentos en AWS, los revisa y los guarda una sola vez. Aquí corre el mismo Python del procesador, dentro de tu navegador.</p>
        </section>

        {falla && <p className="falla" role="alert">No se pudo abrir la demostración: {falla}. Recarga la página para intentarlo de nuevo.</p>}

        <section className="mesa" aria-busy={!taller}>
          <div className="llega">
            <h2>Manda un documento</h2>
            <ul>
              {(taller?.muestras ?? Array.from({ length: 6 }, (_, i) => ({ clave: String(i), nombre: 'Cargando Python…', nota: '\u00a0' }))).map((m) => (
                <li key={m.clave}>
                  <button type="button" className="sobre" disabled={!listo} onClick={() => mandar((t) => t.enviarMuestra(m.clave))}>
                    <strong>{m.nombre}</strong>
                    <span>{m.nota}</span>
                  </button>
                </li>
              ))}
            </ul>
            <label className={`propio${listo ? '' : ' propio--no'}`}>
              <input type="file" accept=".xml,.pdf" disabled={!listo} onChange={elegirArchivo} />
              Usar un archivo mío
              <small>Se lee aquí mismo. No sale de tu equipo.</small>
            </label>
          </div>

          <div className="proceso">
            <fieldset className="via" disabled={caido || !listo}>
              <legend>¿Dónde muere el proceso?</legend>
              <div className="via__riel">
                {CORTES.map((c, i) => (
                  <div className="via__tramo" key={c.texto}>
                    {i > 0 && <div className="etapa"><b>{ETAPAS[i - 1].nombre}</b><span>{ETAPAS[i - 1].donde}</span></div>}
                    <label className="corte" title={`Muere ${c.texto}`}>
                      <input type="radio" name="corte" checked={!caido && corte === i} onChange={() => setCorte(i)} />
                      <span className="corte__marca" aria-hidden="true" />
                      <span className="solo-lector">Muere {c.texto}</span>
                    </label>
                  </div>
                ))}
              </div>
              <label className="opcion"><input type="radio" name="corte" checked={!caido && corte === null} onChange={() => setCorte(null)} />No muere</label>
              <p className={`via__dice${caido || corte !== null ? '' : ' via__dice--bien'}`}>{caido ? 'S3 no contesta: todos los intentos fallan.' : corte === null ? 'El primer intento termina bien.' : `El primer intento muere ${CORTES[corte].texto}.`}</p>
            </fieldset>
            <label className="opcion opcion--caido"><input type="checkbox" checked={caido} disabled={!listo} onChange={(e) => setCaido(e.target.checked)} />Que S3 no conteste y fallen todos los intentos</label>

            <div className="intentos" aria-live="polite">
              {!intentos.length && <p className="vacio">{taller ? 'Manda un documento para ver cada intento paso por paso.' : 'Preparando Python. La primera vez descarga unos 6 MB.'}</p>}
              {intentos.map((i) => (
                <article className={`intento${i.murio ? ' intento--murio' : ''}`} key={`${i.entrada}-${i.intento}`}>
                  <h3>Intento {i.intento}<span>{i.nombre}</span></h3>
                  <ol>
                    {i.pasos.map((p, n) => {
                      const cortado = i.murio && n === i.pasos.length - 1;
                      return <li key={n} className={cortado && p.fin === 'antes' ? 'no-hecho' : ''}>{p.texto}{p.fin === 'ya estaba' && <em> ya estaba</em>}</li>;
                    })}
                  </ol>
                  {i.murio && <p className="muerte">{sinS3 ? 'S3 no contestó.' : 'El proceso murió.'}{i.intento < INTENTOS && ' El mensaje reaparece en la cola a los 3 minutos.'}</p>}
                </article>
              ))}
              {!ocupado && ultimo?.murio && ultimo.intento >= INTENTOS && <p className="apartado">Falló cinco veces, así que se apartó para que alguien lo revise. No se perdió.</p>}
            </div>
            {revision > 0 && !ocupado && (
              <div className="revision">
                <p><b>{revision === 1 ? 'Un documento espera' : `${revision} documentos esperan`} revisión.</b> Cuando S3 vuelva, basta con regresarlos a la cola.</p>
                <button type="button" className="boton boton--fuerte" onClick={devolver}>Arreglar S3 y devolver</button>
              </div>
            )}
            {aviso && <p className="aviso" role="status">{aviso}</p>}
          </div>

          <div className="archivo">
            <h2>En qué quedaron</h2>
            {estado?.registros.length
              ? <ul>{estado.registros.slice(0, 8).map((r) => <Ficha key={r.entrada} r={r} />)}</ul>
              : <p className="vacio">Todavía no hay documentos.</p>}
            {estado && (
              <dl className="cajones">
                <div><dt>Entrada</dt><dd>{estado.archivos.entrada}</dd></div>
                <div><dt>Aceptados</dt><dd>{estado.archivos.aceptados}</dd></div>
                <div><dt>Rechazados</dt><dd>{estado.archivos.rechazados}</dd></div>
              </dl>
            )}
            {estado && <p className="cajones__nota">Archivos en cada carpeta de S3</p>}
          </div>
        </section>

        <section className="tormenta">
          <div>
            <h2>Ahora con 300 documentos</h2>
            <p>El proceso muere al azar, muchas veces y en cualquier paso. Al final se cuentan las piezas: cada archivo debe tener un resultado y cada factura debe estar guardada una vez.</p>
            <button type="button" className="boton boton--fuerte" disabled={!listo} onClick={() => setCuenta(taller!.tormenta(300, semilla.current++))}>{cuenta ? 'Repetir con otros cortes' : 'Mandar los 300'}</button>
          </div>
          <dl aria-live="polite">
            <div><dt>Veces que murió</dt><dd>{cuenta?.muertes ?? '–'}</dd></div>
            <div className="cero"><dt>Documentos perdidos</dt><dd>{cuenta?.perdidos ?? '–'}</dd></div>
            <div className="cero"><dt>Guardados dos veces</dt><dd>{cuenta?.repetidos ?? '–'}</dd></div>
            <div className="cero"><dt>Copias sobrantes</dt><dd>{cuenta?.huerfanos ?? '–'}</dd></div>
          </dl>
        </section>

        <section className="porque">
          <h2>Por qué funciona</h2>
          <ol>
            <li><b>Primero la copia, luego el registro, al final el borrado.</b> En cualquier punto donde muera, el original sigue ahí o el resultado ya quedó anotado.</li>
            <li><b>Cada archivo se guarda con el nombre de su huella.</b> Copiarlo dos veces deja el mismo archivo, no dos.</li>
            <li><b>La base de datos decide quién llegó primero.</b> Archivo, documento y folio fiscal se anotan juntos o no se anota ninguno.</li>
          </ol>
        </section>
      </main>

      <footer>
        <p>Demostración con facturas ficticias. No valida facturas ante el SAT ni sustituye tu revisión.</p>
        <p><button type="button" className="enlace-descargo" onClick={abrirDescargo}>Descargo de responsabilidad</button> · Hecho por <a href="https://christianivandev.github.io/">Christian Espinoza</a></p>
      </footer>

      <Aviso
        clave="buzon:descargo:v1"
        nombre="Buzón"
        fuenteOficial="tus propios documentos y revisa los permisos y costos de tu cuenta de AWS"
        especificos={[
          <><strong>No consulta al SAT.</strong> Revisa que el XML esté completo y que sus sumas cuadren; no comprueba el sello ni si la factura sigue vigente.</>,
          <><strong>Tus archivos no se envían.</strong> Si pruebas con uno tuyo, se lee en esta página y desaparece al cerrarla.</>,
        ]}
      />
    </div>
  );
}

function Ficha({ r }: { r: Registro }) {
  const d = r.datos;
  return (
    <li className={`ficha ficha--${r.estado}`}>
      <span className="sello">{SELLO[r.estado]}</span>
      <strong>{r.nombre}</strong>
      <span>
        {r.estado === 'aceptado' && (d.total ? `${d.rfc_emisor}, total $${d.total} ${d.moneda}` : 'Documento PDF completo.')}
        {r.estado === 'duplicado' && 'Es idéntico a uno guardado. No se repite.'}
        {r.estado === 'rechazado' && r.mensaje}
      </span>
    </li>
  );
}
