# Decisiones

Cada una dice qué se eligió, qué se descartó y qué se pierde con ella.

## 1. Una cola entre S3 y el procesador

S3 puede llamar a Lambda directamente. Se puso SQS en medio porque ahí un mensaje que falla espera, se reintenta y, tras cinco intentos, se aparta sin perderse. **Se pierde:** unos segundos y una pieza más que vigilar.

## 2. Aceptar que un aviso llegue dos veces

SQS normal entrega cada mensaje *al menos* una vez. La variante FIFO evita algunos repetidos, pero no cubre el caso difícil: el proceso que muere después de guardar y antes de avisar que terminó. Como ese caso existe siempre, todo el recorrido se puede repetir sin efectos nuevos y la cola normal basta.

## 3. Copiar, anotar y borrar, en ese orden

S3 y DynamoDB no comparten transacción. Con este orden, si el proceso muere:

| Murió después de | Qué queda | Qué hace el reintento |
| --- | --- | --- |
| Copiar | Original y copia, sin registro | Repite la copia sobre sí misma y anota |
| Anotar | Original, copia y registro | Ve que ya está anotado y solo borra |
| Borrar | Copia y registro | No encuentra el original y termina |

**Queda un hueco conocido:** dos procesos atienden a la vez el mismo aviso de un folio ya usado, y uno muere justo después de copiar, cuando el otro ya terminó. Puede sobrar un archivo en `aceptados/` sin registro. No es un documento aceptado, porque eso lo decide la tabla.

## 4. Una transacción con tres filas

El archivo recibido, el documento (por su huella SHA-256) y el folio fiscal se anotan juntos, cada uno con la condición de no existir. Preguntar primero y guardar después dejaría pasar dos facturas con el mismo folio.

## 5. Leer el XML con `expat` y no con una biblioteca

Lambda ya lo trae, así que no hay dependencias que empaquetar ni actualizar. Se rechaza cualquier DTD o entidad antes de expandirla. **Se pierde:** no se valida contra el esquema completo del SAT; se revisan los datos que se usan y que las sumas cuadren.

## 6. OpenTofu y Moto, para no gastar

OpenTofu es la continuación libre de Terraform y usa los mismos archivos. Moto simula AWS sin cuenta ni registro. Lo que no comprueba está en el [README](../README.md#qué-no-está-probado).

## 7. Bitácora sin datos de la factura

Solo se anota el resultado, el motivo y el inicio de la huella. Ni RFC, ni importes, ni folios. Una prueba lo vigila.
