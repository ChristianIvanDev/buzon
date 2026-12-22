<img src="demo/public/favicon.svg" width="72" height="72" alt="">

# Buzón

**Recibe facturas y documentos en AWS sin perder ni duplicar ninguno.** Un archivo llega a S3, pasa por una cola, una función de Python lo revisa y queda aceptado, rechazado con su motivo o marcado como repetido. Si el proceso muere a la mitad, el siguiente intento termina el trabajo.

*[English summary](#english)*

**Mátalo tú:** https://christianivandev.github.io/buzon/

La demostración corre dentro de tu navegador **los mismos archivos de Python** que usa la función de AWS.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/principal-oscuro.png">
  <img alt="Demostración de Buzón: se elige un documento y el paso donde muere el proceso; el segundo intento lo termina y el resultado aparece a la derecha" src="docs/principal-claro.png">
</picture>

## Cómo funciona

```mermaid
flowchart LR
  P[Quien manda] -->|pide permiso| A[API]
  P -->|sube el archivo| E[(S3 entrada)]
  E --> Q[Cola SQS]
  Q --> L[Procesador<br>Lambda]
  L --> S[(S3 aceptados<br>y rechazados)]
  L --> D[(DynamoDB)]
  Q -->|5 fallas| R[Cola de revisión] --> M[Alarma]
  A --> D
```

La parte difícil no es leer el archivo. Es que la cola puede entregar el mismo aviso dos veces, y que el proceso puede morir entre guardar el archivo y anotar que lo guardó. Buzón lo resuelve con tres reglas:

1. **Primero la copia, luego el registro, al final el borrado.** En cualquier punto donde muera, el original sigue ahí o el resultado ya quedó anotado.
2. **Cada archivo aceptado se llama como su huella SHA-256.** Copiarlo dos veces deja el mismo archivo.
3. **La base de datos decide quién llegó primero.** Archivo, documento y folio fiscal se anotan en una sola transacción.

El recorrido completo cabe en menos de 100 líneas: [`buzon/flujo.py`](buzon/flujo.py). Las razones y lo que se descartó están en [`docs/DECISIONES.md`](docs/DECISIONES.md).

## Qué revisa

- **Facturas CFDI 4.0:** datos obligatorios, folio fiscal, que los conceptos sumen el subtotal y que descuentos e impuestos, también los locales, den el total.
- **PDF:** que esté completo.
- **Archivos peligrosos:** cualquier XML con DTD o entidades se rechaza sin abrirlas, y nada pasa de 5 MB.

## Pruebas

- **Muerte en cada paso.** Se corre el flujo matando el proceso en cada llamada, antes y después de hacerla. El resultado final siempre es el mismo que sin cortes.
- **Dos procesos a la vez.** Se recorren las 3,432 maneras de intercalarlos, en cuatro escenarios.
- **Infraestructura aplicada.** OpenTofu crea los recursos de `infra/` en un AWS simulado, y ahí se sube, procesa y consulta de punta a punta.
- **Permisos justos.** Se anota cada llamada a AWS y se compara con la política de cada función: no falta ninguno y no sobra ninguno de S3 ni de DynamoDB.

```sh
python -m venv .venv && . .venv/bin/activate   # en Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt            # también hace falta OpenTofu
pytest -n 4 --dist loadgroup
```

No necesitas cuenta de AWS. Tarda cerca de dos minutos, casi todos en esperas que el proveedor de AWS hace a propósito.

### Un error que encontraron

La primera versión perdía la cuenta en un caso: si el proceso moría justo después de anotar un folio repetido, el reintento volvía a copiar la factura rechazada a la carpeta de aceptadas y la dejaba ahí. La prueba de muerte en cada paso lo señaló. Ahora, quien descubre que otro intento ya terminó quita su copia si no es la definitiva.

## Qué no está probado

**Nunca se ha aplicado en una cuenta real de AWS.** Este proyecto se hizo sin gastar, así que todo corre contra [Moto](https://github.com/getmoto/moto). El simulador tiene límites:

- No revisa permisos por recurso; por eso se evalúan aparte, con las políticas aplicadas.
- No hace cumplir el tope de tamaño ni el nombre del permiso de subida; se comprueba que vayan firmados.
- Las pruebas llaman a las funciones directamente, no dentro de un contenedor de Lambda.
- No mide tiempos ni costos reales.

Si la aplicas en tu cuenta, AWS puede cobrarte.

## Qué no hace

- No consulta al SAT: no comprueba el sello ni si la factura sigue vigente.
- No busca virus en los PDF.
- La API pide credenciales de AWS y no separa clientes: quien puede llamarla ve todas las facturas.

Las facturas llevan datos fiscales. Si la usas con las de otras personas, necesitas tu aviso de privacidad y decidir cuánto tiempo las guardas. Los rechazados se borran a los 30 días; los aceptados no se borran solos.

Qué hacer cuando suena una alarma: [`docs/OPERACION.md`](docs/OPERACION.md).

## Descargo de responsabilidad

Se ofrece tal cual, sin garantía. La demostración usa facturas ficticias y pide aceptar este descargo al abrirla.

## English

Buzón takes in Mexican e-invoices (CFDI 4.0) and PDFs on AWS and stores each one exactly once, even when the worker crashes halfway. Files go from S3 through SQS to a Python Lambda, which validates them and records the outcome in DynamoDB with a single conditional transaction. Tests kill the worker before and after every call, run every interleaving of two concurrent workers, and apply the real OpenTofu/Terraform code to a simulated AWS. The [live demo](https://christianivandev.github.io/buzon/) runs the same Python in your browser. It has not been deployed to a real AWS account.

## Licencia

MIT. La demostración usa [Pyodide](https://pyodide.org) (MPL 2.0).
