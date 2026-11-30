# Spec Delta

## ADDED Requirements

### Requirement: Invocación en streaming por nombre lógico

La capa de abstracción DEBE (MUST) ofrecer una modalidad de invocación que entregue la respuesta en fragmentos a medida que el proveedor los genera, resolviendo el proveedor únicamente a partir del nombre lógico configurado. Los fragmentos DEBEN (MUST) tener una forma uniforme para cualquier proveedor, sin que el código de negocio seleccione proveedor ni construya clientes por petición. Al agotarse los fragmentos, la capa DEBE (MUST) exponer el modelo físico que respondió, el proveedor, los tokens de entrada, salida y total, y el coste estimado en USD, o `null` cuando no pueda calcularse.

#### Scenario: Resolución del nombre lógico en streaming

- **WHEN** el servicio solicita una estimación en streaming con el nombre lógico configurado
- **THEN** la llamada se resuelve contra el despliegue configurado sin que el código de negocio mencione proveedor ni modelo físico

#### Scenario: Fragmentos uniformes entre proveedores

- **WHEN** se invoca en streaming primero con un despliegue de un proveedor y después con el de otro
- **THEN** el código que consume los fragmentos no necesita cambiar y el cierre expone el modelo, el proveedor y el consumo del despliegue que respondió

#### Scenario: Coste desconocido en streaming

- **WHEN** el modelo que responde en streaming no figura en la tabla de precios
- **THEN** el cierre expone `cost_usd: null` sin hacer fallar la petición

### Requirement: Frontera de failover en streaming

En una invocación en streaming, el failover ordenado entre despliegues DEBE (MUST) aplicarse únicamente mientras no se haya entregado ningún fragmento al cliente. Una vez entregado el primer fragmento, un fallo DEBE (MUST) clasificarse y notificarse sin intentar otro despliegue, de modo que no se retracte ni duplique texto ya emitido.

#### Scenario: Fallo del primario antes del primer fragmento

- **WHEN** el despliegue primario falla en streaming antes de entregar fragmentos y hay un secundario sano
- **THEN** se intenta el secundario y el cierre identifica al proveedor que respondió

#### Scenario: Fallo del primario después del primer fragmento

- **WHEN** el despliegue primario falla después de haberse entregado al menos un fragmento
- **THEN** no se intenta el secundario, el fallo se clasifica con la taxonomía normalizada y la petición termina con error

### Requirement: Presupuesto wall-clock del streaming

La duración total de una petición en streaming DEBE (MUST) estar acotada por un presupuesto configurable, con independencia de que el proveedor siga enviando fragmentos. Si se agota el presupuesto, la invocación DEBE (MUST) abortarse, clasificarse como tiempo agotado y liberar la plaza de concurrencia.

#### Scenario: Proveedor que gotea fragmentos

- **WHEN** el proveedor emite fragmentos de forma continua sin superar el tiempo máximo entre fragmentos, pero la petición supera el presupuesto total configurado
- **THEN** la petición se aborta al alcanzar el presupuesto y el fallo se clasifica como tiempo agotado

#### Scenario: Presupuesto agotado antes del primer fragmento

- **WHEN** se agota el presupuesto total antes de entregar el primer fragmento
- **THEN** la petición termina con el error HTTP correspondiente a tiempo agotado y no supera el presupuesto total declarado

### Requirement: Concurrencia durante el streaming

Una petición en streaming DEBE (MUST) ocupar una plaza del límite de concurrencia desde antes de la llamada al proveedor hasta el cierre del stream, y DEBE (MUST) liberarla cuando el stream termine con éxito, con error o cuando el cliente se desconecte. Una respuesta servida desde el cache NO DEBE (MUST NOT) ocupar plaza ni ser rechazada por falta de capacidad.

#### Scenario: Plaza ocupada durante la generación

- **WHEN** hay un stream en curso y llega una petición que requiere proveedor cuando el límite de concurrencia está agotado
- **THEN** la nueva petición se rechaza de inmediato con el error de capacidad normalizado

#### Scenario: Liberación al cerrar el stream

- **WHEN** un stream termina con éxito, con error o se cancela por desconexión del cliente
- **THEN** la plaza queda disponible para la siguiente petición

#### Scenario: Hit de cache sin plaza

- **WHEN** el límite de concurrencia está agotado y la petición de streaming puede resolverse desde el cache
- **THEN** la petición se atiende desde el cache sin ser rechazada y sin consumir plaza
