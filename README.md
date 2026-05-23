# 🚀 Sistema de Gestión de Comisiones Avanzadas (Casagri)

## 📋 1. Presentación del Desarrollo

| Atributo | Detalle |
| :--- | :--- |
| **Nombre Técnico** | `commission_settlement` |
| **Nombre Comercial** | **Módulo de Liquidación y Control de Comisiones Profesionales** |
| **Autor** | **Ing. Gabriel Torrealba (Software Engineer)** |
| **Sistema** | Odoo 18 (Enterprise & Community) |
| **Lenguajes** | Python 🐍, XML (Odoo Framework) |
| **Orientación** | Automatización financiera, auditoría de ventas y optimización de cobranza. |

### 🎯 Problema que resuelve
El cálculo manual de comisiones suele ser una fuente crítica de errores, falta de transparencia y fricción administrativa. Este módulo resuelve la complejidad de procesar comisiones basadas en la **recaudación real** (cobranza efectiva), gestionando automáticamente penalizaciones por pagos tardíos, deducciones por notas de crédito (diferenciando financieras de físicas) y la conciliación multimoneda (USD/VES), garantizando que la empresa solo pague sobre ingresos efectivamente percibidos.

---

## 💼 2. Lógica de Negocio (Visión Cliente)

Este desarrollo está diseñado para empresas que buscan transformar su fuerza de ventas en una fuerza de **recaudación eficiente**. La filosofía del módulo es: *"Venta cobrada, comisión ganada"*.

### 🌟 Características Principales:
*   **Pago contra Recaudación:** Las comisiones solo se calculan sobre facturas con estado "Pagado" y totalmente conciliadas dentro del periodo seleccionado.
*   **Incentivo de Cobranza Temprana:** Implementa una lógica de "Tramos de Mora". Si un cliente paga fuera de su fecha de vencimiento, el sistema reduce automáticamente el porcentaje de comisión del vendedor, incentivando el seguimiento de los cobros.
*   **Tratamiento Inteligente de Devoluciones:** El sistema detecta automáticamente si una Nota de Crédito es una devolución de producto (resta comisión) o un ajuste financiero (ajusta la base imponible), protegiendo la rentabilidad de la empresa.
*   **Gestión Multimoneda:** Especialmente adaptado para entornos con tasas de cambio volátiles. Permite liquidar comisiones calculadas en dólares (USD) y pagarlas en moneda local (VES) utilizando tasas históricas automatizadas.
*   **Pagos Masivos y Agrupados:** Facilita la labor de tesorería permitiendo agrupar múltiples liquidaciones de diferentes periodos o vendedores en un solo egreso bancario.

---

## 🛠️ 3. Explicación Técnica (Visión Desarrollador)

### 🏗️ Arquitectura de Modelos

1.  **`commission.settlement`**: Motor principal de cálculo.
    *   Utiliza un método `_prepare_invoice_lines` para realizar el cruce entre `account.move` y los pagos conciliados.
    *   Implementa el helper `_is_financial_cn` que analiza el `display_type` de las líneas de factura para discriminar la lógica contable aplicable.
2.  **`commission.settlement.line`**: Detalle granular de la liquidación.
    *   Implementa `float_round(..., precision_digits=2, rounding_method='HALF-UP')` para garantizar que no existan discrepancias de céntimos en cálculos de grandes volúmenes.
    *   Mantiene trazabilidad total con campos relacionados (`related`) al `partner_id` y `move_id`.
3.  **`commission.settlement.group`**: Modelo de agregación que permite consolidar registros en estado `posted` para su procesamiento masivo.
4.  **`commission.payment.wizard`**: `TransientModel` (Asistente) que gestiona la orquestación del pago. Contiene la lógica de conversión de divisas consultando el histórico en `res.currency.rate`.

###  Extensiones e Integraciones
*   **Herencia Contable:** Se extienden los modelos `account.move` y `account.payment` para inyectar los hooks de estado. Esto permite que, al validar un pago contable, la liquidación de comisión cambie automáticamente a estado `paid`.
*   **Seguridad:** Implementación de validaciones `UserError` que impiden la manipulación de liquidaciones si existen pagos activos vinculados, asegurando la integridad de la auditoría.

---

## 📖 4. Guía de Uso (Visión Funcional)

### 1️⃣ Configuración Inicial
*   Vaya a **Comisiones > Reglas**. Defina su política (Ej: "Vendedores Senior").
*   Establezca si la comisión es fija por vendedor o variable por producto.
*   Configure los tramos de penalización (Ej: De 1 a 15 días de retraso, reducir 1% de la comisión base).
*   Asigne esta regla en la ficha de cada **Vendedor (Usuario)**.

### 2️⃣ Flujo de Liquidación
1.  **Generación:** Cree una nueva Liquidación, seleccione el vendedor y el rango de fechas de pago.
2.  **Cálculo:** Use el botón **"Generar/Actualizar"**. El sistema buscará todas las facturas cobradas por ese vendedor y restará las notas de crédito del periodo.
3.  **Auditoría:** Revise las líneas de detalle. El sistema indicará cuántos días de mora tuvo cada pago y qué porcentaje efectivo se aplicó.
4.  **Aprobación:** Haga clic en **"Confirmar"**. Esto bloquea el documento y lo deja listo para el departamento de tesorería.

### 3️⃣ Registro de Pago
*   **Individual:** Desde la liquidación confirmada, use **"Registrar Pago"**. El asistente le permitirá elegir el banco y la moneda.
*   **Masivo:** Use **"Grupos de Liquidación"** para seleccionar varias liquidaciones confirmadas y generar un único archivo de pago o transferencia para el beneficiario.

### 4️⃣ Trazabilidad
Desde cualquier factura, podrá navegar directamente hacia la liquidación que la incluyó, manteniendo un control total sobre los egresos por ventas.

---

> **Nota del Autor:** Este módulo ha sido desarrollado bajo los estándares de Odoo 18, garantizando escalabilidad y un rendimiento óptimo en bases de datos de alta transaccionalidad.

---
*Desarrollado por Ing. Gabriel Torrealba.*