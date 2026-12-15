// ================= MÓDULO: PPTO VENTAS VS. DINÁMICA (VISTA 5B) =================
let detalleGlobalPieChart = null;
let currentDetalleGlobalItems = [];
let paginaActualDG = 1;
let dgTotalPdvsPorCiudad = {};
let currentResumenCiudadesDG = [];
let paginaActualCiudadDG = 1;
const ITEMS_CIUDAD_DG = 15;

function cambiarPaginaDG(nuevaPagina) {
      const totalPaginas = Math.max(1, Math.ceil(currentDetalleGlobalItems.length / ITEMS_POR_PAGINA));
      paginaActualDG = Math.min(Math.max(1, nuevaPagina), totalPaginas);
      renderizarTablaDetalleGlobal();
    }

    let dgTotalPdvsPorZona = {};
    function renderizarTablaResumenZonaDG(items) {
      const tbody = document.getElementById('tabla-resumen-zona-dg');
      const tfoot = document.getElementById('tfoot-resumen-zona-dg');
      const badge = document.getElementById('dg-contador-zonas');
      if (!tbody || !tfoot) return;

      const mapaTotZona = dgTotalPdvsPorZona || {};

      const grupos = {};
      (items || []).forEach(r => {
        const z = String(r.zona || 'SIN ZONA').trim();
        if (!grupos[z]) {
          grupos[z] = { zona: z, pdvs: 0, ppto: 0, v12: 0, v6: 0, v2: 0, real: 0, pyg: 0, opt: 0, dec: 0, brecha: 0 };
        }
        const g = grupos[z];
        g.pdvs += 1;
        g.ppto += Number(r.ppto_vta_total_mes || 0);
        g.v12 += Number(r.vta_real_prom_mes || 0);
        g.v6 += Number(r.vta_prom_ultimos_6m || 0);
        g.v2 += Number(r.vta_prom_ultimos_2m || 0);
        g.real += Number(r.planta_real_sin_medicos || 0);
        g.pyg  += Number(r.planta_calc_ppto || 0);
        g.opt  += Number(r.planta_calc_vtar || 0);
        g.dec  += Number(r.planta_final_base_ppto || 0);
        g.brecha += Number(r.brecha_planta || 0);
      });

      const filas = Object.values(grupos).sort((a, b) => b.pdvs - a.pdvs);
      if (badge) badge.innerText = `${filas.length} Zonas`;

      if (!filas.length) {
        tbody.innerHTML = '<tr><td colspan="12" class="py-4 text-center text-slate-400">Sin registros para agrupar por zona.</td></tr>';
        tfoot.innerHTML = '';
        return;
      }

      const totalTarjeta = filas.reduce((acc, g) => acc + g.pdvs, 0);
      const calcPct = (num, base) => base > 0 ? Number((((num - base) / base) * 100).toFixed(1)) : 0;

      let sumaTotalesZonas = 0;
      tbody.innerHTML = filas.map(g => {
        const totZ = mapaTotZona[g.zona.toUpperCase()] || 0;
        sumaTotalesZonas += totZ;
        const pctEnZona = totZ > 0 ? ((g.pdvs / totZ) * 100).toFixed(1) + '%' : '—';
        const pctEnTarjeta = totalTarjeta > 0 ? ((g.pdvs / totalTarjeta) * 100).toFixed(1) + '%' : '0.0%';
        return `
        <tr class="hover:bg-slate-50 cursor-pointer transition" data-zona="${g.zona}">
          <td class="py-2.5 px-3 font-bold text-slate-800 whitespace-nowrap">${g.zona}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold text-slate-700">${g.pdvs}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold text-copgreen-700" title="${g.pdvs} de ${totZ || '?'} PDVs en ${g.zona}">${pctEnZona}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold text-slate-700" title="${g.pdvs} de ${totalTarjeta} PDVs en la tarjeta">${pctEnTarjeta}</td>
          <td class="py-2.5 px-3 text-right font-mono">$${Math.round(g.ppto).toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono">$${Math.round(g.v12).toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(g.v6).toLocaleString()} ${badgeTendencia(calcPct(g.v6, g.v12))}</td>
          <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(g.v2).toLocaleString()} ${badgeTendencia(calcPct(g.v2, g.v12))}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold">${g.real.toFixed(1).replace('.0', '')}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-copgreen-700">${g.pyg.toFixed(1).replace('.0', '')}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-teal-700">${g.opt.toFixed(1).replace('.0', '')}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-emerald-900 bg-emerald-50/40">${g.dec.toFixed(1).replace('.0', '')}</td>
        </tr>`;
      }).join('');

      const tot = filas.reduce((acc, g) => ({
        pdvs: acc.pdvs + g.pdvs, ppto: acc.ppto + g.ppto, v12: acc.v12 + g.v12, v6: acc.v6 + g.v6, v2: acc.v2 + g.v2,
        real: acc.real + g.real, pyg: acc.pyg + g.pyg, opt: acc.opt + g.opt, dec: acc.dec + g.dec, brecha: acc.brecha + g.brecha
      }), { pdvs: 0, ppto: 0, v12: 0, v6: 0, v2: 0, real: 0, pyg: 0, opt: 0, dec: 0, brecha: 0 });

      const pctTotalEnZonas = sumaTotalesZonas > 0 ? ((tot.pdvs / sumaTotalesZonas) * 100).toFixed(1) + '%' : '—';

      if (tfoot) tfoot.innerHTML = '';
      const wrapZona = tbody.closest('.overflow-auto');
      let barZona = wrapZona && wrapZona.parentElement ? wrapZona.parentElement.querySelector('.dg-total-fijo-bar') : null;
      if (wrapZona && wrapZona.parentElement && !barZona) {
        barZona = document.createElement('div');
        barZona.className = 'dg-total-fijo-bar mb-2.5 px-3 py-2 rounded-lg bg-emerald-50 border border-copgreen-600/30 text-xs font-bold text-slate-900 overflow-x-auto';
        wrapZona.parentElement.insertBefore(barZona, wrapZona);
      }
      if (barZona) {
        barZona.innerHTML = `
          <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 min-w-max">
            <span class="text-copgreen-900 font-extrabold">TOTAL CONSOLIDADO</span>
            <span class="font-mono">PDVs: <b>${tot.pdvs}</b></span>
            <span class="font-mono text-copgreen-800">Part. Zona: <b>${pctTotalEnZonas}</b></span>
            <span class="font-mono">Part. Tarjeta: <b>100.0%</b></span>
            <span class="font-mono">PPTO: <b>$${Math.round(tot.ppto).toLocaleString()}</b></span>
            <span class="font-mono">Vta 12M: <b>$${Math.round(tot.v12).toLocaleString()}</b></span>
            <span class="font-mono">Prom 6M: <b>$${Math.round(tot.v6).toLocaleString()}</b> ${badgeTendencia(calcPct(tot.v6, tot.v12))}</span>
            <span class="font-mono">Prom 2M: <b>$${Math.round(tot.v2).toLocaleString()}</b> ${badgeTendencia(calcPct(tot.v2, tot.v12))}</span>
            <span class="font-mono">Real: <b>${tot.real.toFixed(1).replace('.0', '')}</b></span>
            <span class="font-mono text-copgreen-800">Comercial: <b>${tot.pyg.toFixed(1).replace('.0', '')}</b></span>
            <span class="font-mono text-teal-800">Óptima Vta: <b>${tot.opt.toFixed(1).replace('.0', '')}</b></span>
            <span class="font-mono text-emerald-950 bg-emerald-100 px-2 py-0.5 rounded">Decisión Final: <b>${tot.dec.toFixed(1).replace('.0', '')}</b></span>
          </div>`;
      }
    }

// ===================================================================
    // VISTA 5B: DETALLE PDV P&G vs VTA + GRÁFICA PASTEL
    // ===================================================================
    function badgeConcepto(diag) {
      const map = {
        VENTA_SUPERA_PPTO: ['🔥 Venta > PPTO', 'bg-teal-50 text-teal-800 border-teal-200'],
        ACELERACION_COMERCIAL: ['📈 Aceleración', 'bg-emerald-50 text-emerald-800 border-emerald-200'],
        ENFRIAMIENTO_RIESGO_PYG: ['📉 Riesgo de Margen por Caida de Ventas', 'bg-rose-50 text-rose-800 border-rose-200'],
        ESTABLE_ALINEADO: ['✅ Estable', 'bg-slate-100 text-slate-700 border-slate-200'],
      };
      const [label, cls] = map[diag] || [diag, 'bg-slate-100 text-slate-600 border-slate-200'];
      return `<span class="px-2 py-0.5 rounded-full border text-[10px] font-bold whitespace-nowrap ${cls}">${label}</span>`;
    }

    function seleccionarConceptoDG(concepto) {
      const sel = document.getElementById('dg-filtro-concepto');
      sel.value = (sel.value === concepto) ? '' : concepto;
      cargarDetallePDVGlobal();
    }

    function poblarSelectorCiudadesDG(zonaSeleccionada) {
      const selCiudad = document.getElementById('dg-filtro-ciudad');
      if (!selCiudad) return;
      const valorPrevio = selCiudad.value;
      selCiudad.innerHTML = '<option value="">Todas las Ciudades</option>';
      const filtradas = zonaSeleccionada ? catalogoCiudades.filter(c => c.zona === zonaSeleccionada) : catalogoCiudades;
      const mapa = new Map();
      filtradas.forEach(c => mapa.set(c.ciudad, (mapa.get(c.ciudad) || 0) + c.num_pdv));
      Array.from(mapa.entries()).sort((a, b) => a[0].localeCompare(b[0])).forEach(([ciudad, conteo]) => {
        const opt = document.createElement('option');
        opt.value = ciudad;
        opt.textContent = `${ciudad} (${conteo})`;
        selCiudad.appendChild(opt);
      });
      if (mapa.has(valorPrevio)) selCiudad.value = valorPrevio;
    }

    function alCambiarZonaDG() {
      poblarSelectorCiudadesDG(document.getElementById('dg-filtro-zona').value);
      cargarDetallePDVGlobal();
    }

    function limpiarFiltrosDetalleGlobal() {
      document.getElementById('dg-filtro-zona').value = '';
      poblarSelectorCiudadesDG('');
      document.getElementById('dg-filtro-ciudad').value = '';
      document.getElementById('dg-filtro-concepto').value = '';
      document.getElementById('dg-buscar-pdv').value = '';
      cargarDetallePDVGlobal();
    }

    let _dgReqSeq = 0;
    async function cargarDetallePDVGlobal() {
      const mySeq = ++_dgReqSeq;
      const zona = document.getElementById('dg-filtro-zona').value;
      const ciudad = document.getElementById('dg-filtro-ciudad').value;
      const concepto = document.getElementById('dg-filtro-concepto').value;
      const buscar = document.getElementById('dg-buscar-pdv').value;

      const params = new URLSearchParams();
      if (zona) params.append('zona', zona);
      if (ciudad) params.append('ciudad', ciudad);
      if (concepto) params.append('diagnostico', concepto);
      if (buscar) params.append('buscar', buscar);

      const resp = await fetch(`/api/detalle-pdv-global?${params.toString()}`);
      if (!resp.ok) return mostrarToast('Error cargando Detalle PDV PPTO vs Vta');
      const d = await resp.json();
      if (mySeq !== _dgReqSeq) return;

      document.getElementById('dg-contexto-badge').innerText = d.contexto;
      document.getElementById('dg-total-ctx').innerText = `${d.total_pdvs_contexto} PDVs`;
      document.getElementById('dg-contador-tabla').innerText = `Mostrando ${d.items.length} de ${d.total_filtrados} PDVs`;

      const p = d.participacion;
      const cardsMeta = [
        {
          key: 'VENTA_SUPERA_PPTO',
          titulo: '🔥 VENTA REAL SUPERA AL PPTO',
          color: 'border-teal-600/40 bg-teal-50/40 text-teal-900',
          numCls: 'text-teal-800',
          desc: 'Droguerías cuyo promedio real 12M supera al presupuesto. Riesgo de subdotación comercial si se limita solo por PPTO.'
        },
        {
          key: 'ACELERACION_COMERCIAL',
          titulo: '📈 ACELERACIÓN (ÚLT. 6M / 2M)',
          color: 'border-copgreen-600/40 bg-copgreen-50/40 text-copgreen-900',
          numCls: 'text-copgreen-700',
          desc: 'Tiendas mejorando su tendencia comercial en el último semestre o últimos 2 meses (+6% o más). Candidatas a refuerzo trimestral.'
        },
        {
          key: 'ENFRIAMIENTO_RIESGO_PYG',
          titulo: '📉 RIESGO DE MARGEN POR CAIDA DE VENTAS',
          color: 'border-rose-500/40 bg-rose-50/40 text-rose-900',
          numCls: 'text-rose-700',
          desc: 'Tiendas con caída de tendencia en últimos 6M o 2M. Asignar planta por encima de su venta real deteriora el margen del PPTO.'
        },
        {
          key: 'ESTABLE_ALINEADO',
          titulo: '✅ ESTABLES Y ALINEADAS',
          color: 'border-slate-300 bg-slate-50 text-slate-800',
          numCls: 'text-slate-700',
          desc: 'Puntos de venta donde el presupuesto y la tracción reciente de ventas guardan coherencia operativa.'
        },
      ];

      document.getElementById('dg-cards-participacion').innerHTML = cardsMeta.map(cm => {
        const info = p[cm.key] || { count: 0, pct: 0 };
        const esActivo = concepto === cm.key;
        const activo = esActivo
          ? 'ring-2 ring-copgreen-600 shadow-md scale-[1.01]'
          : (concepto ? 'opacity-60 hover:opacity-100' : '');
        const indicador = esActivo
          ? '<span class="inline-flex items-center justify-center w-4 h-4 rounded-full bg-copgreen-600 text-white text-[10px] font-bold shrink-0">✓</span>'
          : '<span class="inline-flex items-center justify-center w-4 h-4 rounded-full bg-slate-200/80 text-slate-500 group-hover:bg-copgreen-600 group-hover:text-white text-[10px] transition shrink-0">▸</span>';
        return `
          <div onclick="seleccionarConceptoDG('${cm.key}')" role="button" tabindex="0" class="group cursor-pointer border-2 ${cm.color} ${activo} rounded-xl p-4 transition-all duration-150 hover:-translate-y-0.5 hover:shadow-md active:scale-[0.99]">
            <div class="flex justify-between items-center gap-2">
              <span class="text-xs font-extrabold flex items-center gap-1.5">${indicador}<span>${cm.titulo}</span></span>
              <div class="flex items-center gap-2 shrink-0">
                <span class="text-xl font-extrabold ${cm.numCls}">${info.count}</span>
                <span class="px-2 py-0.5 rounded bg-white/80 border text-xs font-extrabold font-mono ${cm.numCls}">${String(Number(info.pct || 0).toFixed(1)).replace('.', ',')}%</span>
              </div>
            </div>
            <p class="text-[11px] text-slate-600 mt-1.5">${cm.desc}</p>
            <div class="mt-2 flex justify-end">
              <span class="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full transition-opacity duration-150 ${esActivo ? 'bg-copgreen-600 text-white opacity-100' : 'bg-white/90 text-copgreen-700 border border-copgreen-600/30 opacity-0 group-hover:opacity-100'}">
                ${esActivo ? '✓ Filtro activo · Clic para quitar' : 'Clic para filtrar ▸'}
              </span>
            </div>
          </div>`;
      }).join('');

      // Gráfica Pastel (Doughnut)
      const ctxPie = document.getElementById('detalleGlobalPieChart').getContext('2d');
      if (detalleGlobalPieChart) detalleGlobalPieChart.destroy();
      detalleGlobalPieChart = new Chart(ctxPie, {
        type: 'doughnut',
        data: {
          labels: [
            `Venta > PPTO (${p.VENTA_SUPERA_PPTO.pct}%)`,
            `Aceleración 6M/2M (${p.ACELERACION_COMERCIAL.pct}%)`,
            `Riesgo de Margen por Caida de Ventas (${p.ENFRIAMIENTO_RIESGO_PYG.pct}%)`,
            `Estables (${p.ESTABLE_ALINEADO.pct}%)`
          ],
          datasets: [{
            data: [
              p.VENTA_SUPERA_PPTO.count,
              p.ACELERACION_COMERCIAL.count,
              p.ENFRIAMIENTO_RIESGO_PYG.count,
              p.ESTABLE_ALINEADO.count
            ],
            backgroundColor: ['#38761D', '#6AA84F', '#A2C98A', '#D9EAD3'],
            borderWidth: 2,
            borderColor: '#ffffff'
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '52%',
          layout: { padding: { top: 26, bottom: 26, left: 36, right: 20 } },
          onHover: (event, elements) => {
            if (event?.native?.target) {
              event.native.target.style.cursor = elements.length ? 'pointer' : 'default';
            }
          },
          onClick: (_event, elements) => {
            if (!elements.length) return;
            const conceptosPie = [
              'VENTA_SUPERA_PPTO',
              'ACELERACION_COMERCIAL',
              'ENFRIAMIENTO_RIESGO_PYG',
              'ESTABLE_ALINEADO'
            ];
            const elegido = conceptosPie[elements[0].index];
            const sel = document.getElementById('dg-filtro-concepto');
            if (sel && elegido) {
              sel.value = (sel.value === elegido) ? '' : elegido;
              cargarDetallePDVGlobal();
            }
          },
          plugins: {
            legend: {
              position: 'right',
              labels: { boxWidth: 12, font: { size: 11, weight: '600' } },
              onClick: (_e, legendItem) => {
                const conceptosPie = [
                  'VENTA_SUPERA_PPTO',
                  'ACELERACION_COMERCIAL',
                  'ENFRIAMIENTO_RIESGO_PYG',
                  'ESTABLE_ALINEADO'
                ];
                const elegido = conceptosPie[legendItem.index];
                const sel = document.getElementById('dg-filtro-concepto');
                if (sel && elegido) {
                  sel.value = (sel.value === elegido) ? '' : elegido;
                  cargarDetallePDVGlobal();
                }
              }
            },
            tooltip: {
              callbacks: {
                label: (ctx) => ` ${ctx.raw} PDVs de ${d.total_pdvs_contexto}`
              }
            }
          }
        },
        plugins: [{
          id: 'dgPieLabels',
          afterDatasetsDraw(chart) {
            const { ctx } = chart;
            const ds = chart.data.datasets[0];
            const meta = chart.getDatasetMeta(0);
            const tot = (ds.data || []).reduce((a, b) => a + Number(b || 0), 0);
            if (!tot) return;

            const items = [];
            meta.data.forEach((arc, i) => {
              const val = Number(ds.data[i] || 0);
              if (val <= 0) return;
              const pctNum = (val / tot) * 100;
              const angle = (arc.startAngle + arc.endAngle) / 2;
              const cos = Math.cos(angle);
              const sin = Math.sin(angle);
              const r0 = arc.outerRadius;
              const r1 = r0 + 13;
              const x0 = arc.x + cos * r0;
              const y0 = arc.y + sin * r0;
              const x1 = arc.x + cos * r1;
              const y1 = arc.y + sin * r1;
              const isRight = cos >= 0;
              items.push({
                x0, y0, x1, y1,
                yLabel: y1,
                isRight,
                label: pctNum.toFixed(1).replace('.', ',') + '%'
              });
            });

            // Separación vertical para evitar superposición en porciones pequeñas cercanas
            [true, false].forEach(side => {
              const group = items.filter(it => it.isRight === side).sort((a, b) => a.yLabel - b.yLabel);
              const minGap = 15;
              for (let i = 1; i < group.length; i++) {
                if (group[i].yLabel - group[i - 1].yLabel < minGap) {
                  group[i].yLabel = group[i - 1].yLabel + minGap;
                }
              }
            });

            ctx.save();
            ctx.font = 'bold 11px sans-serif';
            ctx.textBaseline = 'middle';
            items.forEach(it => {
              const x2 = it.x1 + (it.isRight ? 12 : -12);
              ctx.beginPath();
              ctx.moveTo(it.x0, it.y0);
              ctx.lineTo(it.x1, it.yLabel);
              ctx.lineTo(x2, it.yLabel);
              ctx.strokeStyle = '#38761D';
              ctx.lineWidth = 1.1;
              ctx.stroke();

              ctx.fillStyle = '#1e293b';
              ctx.textAlign = it.isRight ? 'left' : 'right';
              ctx.fillText(it.label, x2 + (it.isRight ? 4 : -4), it.yLabel);
            });
            ctx.restore();
          }
        }]
      });

      const elPieInt = document.getElementById('dg-pie-interpretacion');
      if (elPieInt) {
        const conceptos = [
          { nombre: 'Venta Real Supera al PPTO', c: p.VENTA_SUPERA_PPTO.count, pct: p.VENTA_SUPERA_PPTO.pct },
          { nombre: 'Aceleración Comercial (6M/2M)', c: p.ACELERACION_COMERCIAL.count, pct: p.ACELERACION_COMERCIAL.pct },
          { nombre: 'RIESGO DE MARGEN POR CAIDA DE VENTAS', c: p.ENFRIAMIENTO_RIESGO_PYG.count, pct: p.ENFRIAMIENTO_RIESGO_PYG.pct },
          { nombre: 'Estables y Alineadas', c: p.ESTABLE_ALINEADO.count, pct: p.ESTABLE_ALINEADO.pct }
        ].sort((a, b) => b.c - a.c);
        const dom = conceptos[0];
        elPieInt.innerHTML = `<b>Análisis:</b> <b>${dom.nombre}</b> concentra la mayor participación con <b>${dom.c}</b> de <b>${d.total_pdvs_contexto}</b> PDVs (<b>${dom.pct}%</b>) en el contexto seleccionado.`;
      }

      // Micro-lectura por tarjeta + Análisis Gerencial Consolidado

      const elCardsAnalisis = document.getElementById('dg-cards-analisis');
      if (elCardsAnalisis) {
        const totCtx = Number(d.total_pdvs_contexto || 0);
        const expCount = Number(p.VENTA_SUPERA_PPTO.count || 0) + Number(p.ACELERACION_COMERCIAL.count || 0);
        const expPct = totCtx > 0 ? ((expCount / totCtx) * 100).toFixed(1).replace('.', ',') : '0,0';
        const enfCount = Number(p.ENFRIAMIENTO_RIESGO_PYG.count || 0);
        const enfPct = String(p.ENFRIAMIENTO_RIESGO_PYG.pct || 0).replace('.', ',');
        const estCount = Number(p.ESTABLE_ALINEADO.count || 0);
        const estPct = String(p.ESTABLE_ALINEADO.pct || 0).replace('.', ',');

        let recomendacion = 'Mantener equilibrio operativo y seguimiento mensual por zona.';
        if (totCtx > 0 && (enfCount / totCtx) >= 0.5) {
          recomendacion = 'Priorizar contención de planta y revisión Comercial en las zonas con mayor riesgo por caida de ventas.';
        } else if (totCtx > 0 && (expCount / totCtx) >= 0.35) {
          recomendacion = 'Evaluar redistribución o refuerzo de planta en los PDVs con presión comercial alcista.';
        }

        elCardsAnalisis.innerHTML = `<b>Análisis Gerencial:</b> El bloque en expansión (<b>${expCount} PDVs · ${expPct}%</b>) contrasta frente a <b>${enfCount} PDVs (${enfPct}%)</b> en caida de ventas y <b>${estCount} (${estPct}%)</b> estables. <b>Acción sugerida:</b> ${recomendacion}`;
      }

      dgTotalPdvsPorZona = d.totales_por_zona || {};
      dgTotalPdvsPorCiudad = d.totales_por_ciudad || {};
      currentDetalleGlobalItems = d.items;
      paginaActualDG = 1;
      document.getElementById('dg-contador-tabla').innerText = `${d.total_filtrados} PDVs encontrados`;
      renderizarTablaDetalleGlobal();
    }

    function renderizarTablaDetalleGlobal() {
      if (typeof renderizarTablaResumenZonaDG === 'function') renderizarTablaResumenZonaDG(currentDetalleGlobalItems || []);
      if (typeof renderizarTablaResumenCiudadDG === 'function') renderizarTablaResumenCiudadDG(currentDetalleGlobalItems || [], true);
      const startIdx = (paginaActualDG - 1) * ITEMS_POR_PAGINA;
      const pageItems = currentDetalleGlobalItems.slice(startIdx, startIdx + ITEMS_POR_PAGINA);

      document.getElementById('tabla-detalle-global-pdv').innerHTML = pageItems.map(r => `
        <tr class="group hover:bg-slate-50 transition">
          <td class="py-2.5 px-3 font-mono font-bold text-slate-700 sticky left-0 z-10 bg-white group-hover:bg-slate-50 w-[72px] min-w-[72px]">${r.cod_contable}</td>
          <td class="py-2.5 px-3 sticky left-[72px] z-10 bg-white group-hover:bg-slate-50 border-r border-slate-200 shadow-[2px_0_5px_-2px_rgba(0,0,0,0.06)] min-w-[195px]">
            <div class="font-bold text-slate-800">${r.punto_de_venta}</div>
            <div class="text-[10px] text-slate-500">${r.unidad_negocio} ${r.servicio_24h === 'SI' ? '· 24H' : ''}</div>
          </td>
          <td class="py-2.5 px-3 text-[11px] font-semibold text-slate-700 whitespace-nowrap">${r.ciudad}</td>
          <td class="py-2.5 px-3 text-right font-mono">$${Math.round(Number(r.ppto_vta_total_mes || 0)).toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono">$${Math.round(Number(r.vta_real_prom_mes || 0)).toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(Number(r.vta_prom_ultimos_6m || 0)).toLocaleString()} ${badgeTendencia(r.tendencia_6m_pct)}</td>
          <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(Number(r.vta_prom_ultimos_2m || 0)).toLocaleString()} ${badgeTendencia(r.impulso_2m_pct)}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold">${r.planta_real_sin_medicos}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-copgreen-700">${r.planta_calc_ppto}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-teal-700">${r.planta_calc_vtar}</td>
            <td class="py-2.5 px-3 text-right font-mono font-extrabold text-emerald-900 bg-emerald-50/40">${Number(r.planta_final_base_ppto || 0).toFixed(1).replace('.0', '')}</td>
          <td class="py-2.5 px-3 text-center">${badgeConcepto(r.diagnostico_comercial)}</td>
        </tr>`).join('');

      renderizarControlesPaginacion('paginacion-detalle-global', paginaActualDG, currentDetalleGlobalItems.length, 'cambiarPaginaDG');
    }

function cambiarPaginaCiudadDG(nuevaPagina) {
  const totalPaginas = Math.max(1, Math.ceil(currentResumenCiudadesDG.length / ITEMS_CIUDAD_DG));
  paginaActualCiudadDG = Math.min(Math.max(1, nuevaPagina), totalPaginas);
  renderizarTablaResumenCiudadDG(currentDetalleGlobalItems || [], false);
}

function renderizarTablaResumenCiudadDG(items, resetPagina = true) {
  const tbody = document.getElementById('tbody-resumen-ciudad-dg');
  const badge = document.getElementById('dg-contador-ciudades');
  if (!tbody) return;
  if (!items || !items.length) {
    currentResumenCiudadesDG = [];
    paginaActualCiudadDG = 1;
    if (badge) badge.textContent = '0 Ciudades';
    tbody.innerHTML = '<tr><td colspan="12" class="py-6 text-center text-slate-400">Sin datos para agrupar por ciudad con los filtros actuales.</td></tr>';
    if (typeof renderizarControlesPaginacion === 'function') {
      renderizarControlesPaginacion('paginacion-resumen-ciudad-dg', 1, 0, 'cambiarPaginaCiudadDG', 'Ciudades');
    }
    return;
  }

  const grupos = {};
  items.forEach(r => {
    const c = String(r.ciudad || 'SIN CIUDAD').trim();
    const key = c.toUpperCase();
    if (!grupos[key]) {
      grupos[key] = { ciudad: c, key, pdvs: 0, ppto: 0, v12: 0, v6: 0, v2: 0, real: 0, pyg: 0, opt: 0, dec: 0, brecha: 0 };
    }
    const g = grupos[key];
    g.pdvs += 1;
    g.ppto += Number(r.ppto_vta_total_mes || 0);
    g.v12  += Number(r.vta_real_prom_mes || 0);
    g.v6   += Number(r.vta_prom_ultimos_6m || 0);
    g.v2   += Number(r.vta_prom_ultimos_2m || 0);
    g.real += Number(r.planta_real_sin_medicos || 0);
    g.pyg  += Number(r.planta_calc_ppto || 0);
    g.opt  += Number(r.planta_calc_vtar || 0);
        g.dec  += Number(r.planta_final_base_ppto || 0);
    g.brecha += Number(r.brecha_planta || 0);
  });

  const filas = Object.values(grupos).sort((a, b) => b.pdvs - a.pdvs);
  currentResumenCiudadesDG = filas;
  if (resetPagina) paginaActualCiudadDG = 1;

  const totalPaginas = Math.max(1, Math.ceil(filas.length / ITEMS_CIUDAD_DG));
  if (paginaActualCiudadDG > totalPaginas) paginaActualCiudadDG = totalPaginas;

  if (badge) badge.textContent = `${filas.length} Ciudades`;

  const mapaTotCiudad = dgTotalPdvsPorCiudad || {};
  const tot = filas.reduce((a, g) => ({
    pdvs: a.pdvs + g.pdvs,
    totCiudad: a.totCiudad + Number(mapaTotCiudad[g.key] || 0),
    ppto: a.ppto + g.ppto, v12: a.v12 + g.v12, v6: a.v6 + g.v6, v2: a.v2 + g.v2,
    real: a.real + g.real, pyg: a.pyg + g.pyg, opt: a.opt + g.opt, dec: a.dec + g.dec, brecha: a.brecha + g.brecha
  }), { pdvs: 0, totCiudad: 0, ppto: 0, v12: 0, v6: 0, v2: 0, real: 0, pyg: 0, opt: 0, dec: 0, brecha: 0 });

  const calcPct = (num, den) => den > 0 ? ((num - den) / den) * 100 : 0;
  const inicio = (paginaActualCiudadDG - 1) * ITEMS_CIUDAD_DG;
  const paginaFilas = filas.slice(inicio, inicio + ITEMS_CIUDAD_DG);

  const htmlFilas = paginaFilas.map(g => {
    const totC = Number(mapaTotCiudad[g.key] || 0);
    const pctCiudad = totC > 0 ? ((g.pdvs / totC) * 100).toFixed(1) + '%' : '-';
    const pctTarjeta = tot.pdvs > 0 ? ((g.pdvs / tot.pdvs) * 100).toFixed(1) + '%' : '0.0%';
    return `
      <tr class="hover:bg-slate-50 cursor-pointer transition" data-ciudad="${g.ciudad}">
        <td class="py-2.5 px-3 font-bold text-slate-800 whitespace-nowrap">${g.ciudad}</td>
        <td class="py-2.5 px-3 text-right font-mono font-semibold text-slate-700">${g.pdvs}</td>
        <td class="py-2.5 px-3 text-right font-mono font-bold text-copgreen-700">${pctCiudad}</td>
        <td class="py-2.5 px-3 text-right font-mono text-slate-600">${pctTarjeta}</td>
        <td class="py-2.5 px-3 text-right font-mono text-slate-700">$${Math.round(g.ppto).toLocaleString()}</td>
        <td class="py-2.5 px-3 text-right font-mono text-slate-700">$${Math.round(g.v12).toLocaleString()}</td>
        <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(g.v6).toLocaleString()} ${badgeTendencia(calcPct(g.v6, g.v12))}</td>
        <td class="py-2.5 px-3 text-right font-mono whitespace-nowrap">$${Math.round(g.v2).toLocaleString()} ${badgeTendencia(calcPct(g.v2, g.v12))}</td>
        <td class="py-2.5 px-3 text-right font-mono font-semibold text-slate-800">${g.real.toFixed(1).replace('.0', '')}</td>
        <td class="py-2.5 px-3 text-right font-mono font-bold text-copgreen-700">${g.pyg.toFixed(1).replace('.0', '')}</td>
        <td class="py-2.5 px-3 text-right font-mono font-bold text-teal-700">${g.opt.toFixed(1).replace('.0', '')}</td>
        <td class="py-2.5 px-3 text-right font-mono font-extrabold text-emerald-900 bg-emerald-50/40">${g.dec.toFixed(1).replace('.0', '')}</td>
      </tr>`;
  }).join('');

  const pctTotalEnCiudades = tot.totCiudad > 0 ? ((tot.pdvs / tot.totCiudad) * 100).toFixed(1) + '%' : '-';
  const wrapCiudad = tbody.closest('.overflow-auto');
  let barCiudad = wrapCiudad && wrapCiudad.parentElement ? wrapCiudad.parentElement.querySelector('.dg-total-fijo-bar') : null;
  if (wrapCiudad && wrapCiudad.parentElement && !barCiudad) {
    barCiudad = document.createElement('div');
    barCiudad.className = 'dg-total-fijo-bar mb-2.5 px-3 py-2 rounded-lg bg-emerald-50 border border-copgreen-600/30 text-xs font-bold text-slate-900 overflow-x-auto';
    wrapCiudad.parentElement.insertBefore(barCiudad, wrapCiudad);
  }
  if (barCiudad) {
    barCiudad.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 min-w-max">
        <span class="text-copgreen-900 font-extrabold">TOTAL CONSOLIDADO</span>
        <span class="font-mono">PDVs: <b>${tot.pdvs}</b></span>
        <span class="font-mono text-copgreen-800">Part. Ciudad: <b>${pctTotalEnCiudades}</b></span>
        <span class="font-mono">Part. Tarjeta: <b>100.0%</b></span>
        <span class="font-mono">PPTO: <b>$${Math.round(tot.ppto).toLocaleString()}</b></span>
        <span class="font-mono">Vta 12M: <b>$${Math.round(tot.v12).toLocaleString()}</b></span>
        <span class="font-mono">Prom 6M: <b>$${Math.round(tot.v6).toLocaleString()}</b> ${badgeTendencia(calcPct(tot.v6, tot.v12))}</span>
        <span class="font-mono">Prom 2M: <b>$${Math.round(tot.v2).toLocaleString()}</b> ${badgeTendencia(calcPct(tot.v2, tot.v12))}</span>
        <span class="font-mono">Real: <b>${tot.real.toFixed(1).replace('.0', '')}</b></span>
        <span class="font-mono text-copgreen-800">Comercial: <b>${tot.pyg.toFixed(1).replace('.0', '')}</b></span>
        <span class="font-mono text-teal-800">Óptima Vta: <b>${tot.opt.toFixed(1).replace('.0', '')}</b></span>
        <span class="font-mono text-emerald-950 bg-emerald-100 px-2 py-0.5 rounded">Decisión Final: <b>${tot.dec.toFixed(1).replace('.0', '')}</b></span>
      </div>`;
  }
  tbody.innerHTML = htmlFilas;

  if (typeof renderizarControlesPaginacion === 'function') {
    renderizarControlesPaginacion('paginacion-resumen-ciudad-dg', paginaActualCiudadDG, filas.length, 'cambiarPaginaCiudadDG', 'Ciudades');
  }
}


// === ORDENAMIENTO GENERICO TABLAS PPTO PLANTA FIJA ===
(function initOrdenamientoTablasDetalleGlobal() {
  function parseValorCelda(td) {
    const raw = (td ? td.textContent : '').replace(/\s+/g, ' ').trim();
    if (!raw || raw === '—' || raw === '-' || raw === 'N/A') {
      return { tipo: 'empty', val: null };
    }
    // Extrae el valor principal al inicio (soporta "$5,043,854 ▼ -5.0%", "87.3%", "+12.5", "164.5")
    const m = raw.match(/^([+-]?\$?\s*[\d,]+(?:\.\d+)?)\s*%?/);
    if (m) {
      const numStr = m[1].replace(/[\$,\s]/g, '');
      const num = Number(numStr);
      if (!Number.isNaN(num)) {
        return { tipo: 'num', val: num };
      }
    }
    return { tipo: 'str', val: raw };
  }

  function ordenarTabla(table, colIdx, th) {
    const tbody = table.tBodies && table.tBodies[0];
    if (!tbody) return;
    const filas = Array.from(tbody.querySelectorAll('tr')).filter(tr => !tr.querySelector('td[colspan]'));
    if (filas.length < 2) return;

    const dirActual = th.dataset.sortDir === 'asc' ? 'asc' : (th.dataset.sortDir === 'desc' ? 'desc' : null);
    // Primera pulsación: numérico descendente (mayor a menor), texto ascendente (A-Z)
    const muestra = filas.map(tr => parseValorCelda(tr.cells[colIdx])).find(p => p.tipo !== 'empty');
    const nuevaDir = dirActual ? (dirActual === 'asc' ? 'desc' : 'asc') : (muestra && muestra.tipo === 'num' ? 'desc' : 'asc');

    // Actualizar indicadores visuales en todos los encabezados de esta tabla
    table.querySelectorAll('thead th').forEach(h => {
      delete h.dataset.sortDir;
      const ind = h.querySelector('.dg-sort-ind');
      if (ind) {
        ind.textContent = '↕';
        ind.className = 'dg-sort-ind ml-1 text-[9px] text-slate-400';
      }
    });
    th.dataset.sortDir = nuevaDir;
    const indActivo = th.querySelector('.dg-sort-ind');
    if (indActivo) {
      indActivo.textContent = nuevaDir === 'asc' ? '▲' : '▼';
      indActivo.className = 'dg-sort-ind ml-1 text-[9px] text-copgreen-700 font-bold';
    }

    const factor = nuevaDir === 'asc' ? 1 : -1;
    filas.sort((a, b) => {
      const va = parseValorCelda(a.cells[colIdx]);
      const vb = parseValorCelda(b.cells[colIdx]);
      if (va.tipo === 'empty' && vb.tipo === 'empty') return 0;
      if (va.tipo === 'empty') return 1;
      if (vb.tipo === 'empty') return -1;
      if (va.tipo === 'num' && vb.tipo === 'num') {
        return (va.val - vb.val) * factor;
      }
      return String(va.val).localeCompare(String(vb.val), 'es', { numeric: true, sensitivity: 'base' }) * factor;
    });

    const frag = document.createDocumentFragment();
    filas.forEach(tr => frag.appendChild(tr));
    tbody.appendChild(frag);
  }

  function prepararTablas() {
    const cont = document.getElementById('view-detalle-global');
    if (!cont) return;
    cont.querySelectorAll('table').forEach(table => {
      const ths = table.querySelectorAll('thead th');
      ths.forEach((th, idx) => {
        if (th.dataset.sortReady) return;
        th.dataset.sortReady = '1';
        th.classList.add('cursor-pointer', 'select-none', 'hover:bg-slate-200/70', 'transition');
        th.title = 'Clic para ordenar por esta columna';
        const ind = document.createElement('span');
        ind.className = 'dg-sort-ind ml-1 text-[9px] text-slate-400';
        ind.textContent = '↕';
        th.appendChild(ind);
        th.addEventListener('click', () => ordenarTabla(table, idx, th));
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', prepararTablas);
  } else {
    prepararTablas();
  }
})();


// === UX INTERACTIVA DETALLE GLOBAL (DRILL-DOWN + SCROLL TOP) ===
(function initUXInteractivaDetalleGlobal() {
  function normTxt(s) {
    return String(s || '')
      .replace(/\(\d+\)\s*$/g, '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/\s+/g, ' ')
      .trim()
      .toUpperCase();
  }

  function inyectarEstilosFilas() {
    if (document.getElementById('dg-ux-styles')) return;
    const st = document.createElement('style');
    st.id = 'dg-ux-styles';
    st.textContent = `
      #tabla-resumen-zona-dg tr, #tbody-resumen-ciudad-dg tr { cursor: pointer; transition: background-color 120ms ease; }
      #tabla-resumen-zona-dg tr:hover, #tbody-resumen-ciudad-dg tr:hover { background-color: #f0fdf4 !important; }
      @keyframes dgGhostRipple {
        0% { transform: scale(0.4); opacity: 0.85; }
        100% { transform: scale(2.2); opacity: 0; }
      }
      .dg-ghost-ripple {
        position: fixed; width: 22px; height: 22px; border-radius: 9999px;
        border: 2px solid #38761D; background: rgba(56, 118, 29, 0.18);
        pointer-events: none; z-index: 60; animation: dgGhostRipple 650ms ease-out forwards;
      }
    `;
    document.head.appendChild(st);
  }

  function buscarValorEnSelect(selectEl, textos) {
    if (!selectEl) return null;
    const opts = Array.from(selectEl.options).filter(o => o.value);
    for (const raw of textos) {
      const target = normTxt(raw);
      if (!target) continue;
      const match = opts.find(o => normTxt(o.value) === target || normTxt(o.textContent) === target);
      if (match) return match.value;
    }
    return null;
  }

  function configurarDrillDown() {
    const vista = document.getElementById('view-detalle-global');
    if (!vista || vista.dataset.drillDelegated) return;
    vista.dataset.drillDelegated = '1';

    vista.addEventListener('click', (e) => {
      const trZona = e.target.closest('#tabla-resumen-zona-dg tr');
      if (trZona && !trZona.querySelector('td[colspan]')) {
        const selZona = document.getElementById('dg-filtro-zona');
        const selCiudad = document.getElementById('dg-filtro-ciudad');
        const val = buscarValorEnSelect(selZona, [trZona.dataset.zona, trZona.cells[0]?.textContent]);
        if (!val) return;
        const nuevo = (normTxt(selZona.value) === normTxt(val)) ? '' : val;
        selZona.value = nuevo;
        if (typeof poblarSelectorCiudadesDG === 'function') poblarSelectorCiudadesDG(nuevo);
        if (selCiudad) selCiudad.value = '';
        if (typeof cargarDetallePDVGlobal === 'function') cargarDetallePDVGlobal();
        return;
      }

      const trCiudad = e.target.closest('#tbody-resumen-ciudad-dg tr');
      if (trCiudad && !trCiudad.querySelector('td[colspan]')) {
        const selCiudad = document.getElementById('dg-filtro-ciudad');
        const val = buscarValorEnSelect(selCiudad, [trCiudad.dataset.ciudad, trCiudad.cells[0]?.textContent, trCiudad.cells[1]?.textContent]);
        if (!val) return;
        selCiudad.value = (normTxt(selCiudad.value) === normTxt(val)) ? '' : val;
        if (typeof cargarDetallePDVGlobal === 'function') cargarDetallePDVGlobal();
      }
    });
  }

  function configurarBotonSubir() {
    const btn = document.getElementById('btn-scroll-top');
    if (!btn || btn.dataset.ready) return;
    btn.dataset.ready = '1';
    const mainEl = document.querySelector('main');

    const toggleBtn = () => {
      const y = Math.max(window.scrollY || 0, mainEl ? mainEl.scrollTop : 0);
      btn.classList.toggle('hidden', y < 280);
    };

    window.addEventListener('scroll', toggleBtn, { passive: true });
    if (mainEl) mainEl.addEventListener('scroll', toggleBtn, { passive: true });

    btn.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
      if (mainEl) mainEl.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  function acoplarBarraFiltros() {
    const mainEl = document.querySelector('main');
    if (!mainEl) return;
    mainEl.style.scrollBehavior = 'smooth';
    if (getComputedStyle(mainEl).overflowY !== 'visible') {
      const pt = parseFloat(getComputedStyle(mainEl).paddingTop) || 0;
      ['dg-barra-filtros', 'ej-barra-filtros', 'exp-barra-filtros', 'gspn-barra-filtros'].forEach(id => {
        const b = document.getElementById(id);
        if (b) b.style.top = `${-pt}px`;
      });
    }
  }

  function lanzarGuiaCursorTarjetas() {
    const KEY_APRENDIDO = 'dg_card_click_aprendido';
    const cont = document.getElementById('dg-cards-participacion');
    if (!cont) return;

    // Marcar como aprendido apenas el usuario haga clic en cualquier tarjeta
    if (!cont.dataset.learnBound) {
      cont.dataset.learnBound = '1';
      cont.addEventListener('click', (e) => {
        if (e.target.closest('[role="button"]')) {
          localStorage.setItem(KEY_APRENDIDO, '1');
        }
      });
    }

    if (localStorage.getItem(KEY_APRENDIDO) === '1') return;

    let ejecutado = false;
    const intentar = () => {
      if (ejecutado || localStorage.getItem(KEY_APRENDIDO) === '1') return;
      const vista = document.getElementById('view-detalle-global');
      const card = cont.querySelector('[role="button"]');
      if (!vista || vista.classList.contains('hidden') || !card) return;
      const rect = card.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0 || rect.top < 0 || rect.top > window.innerHeight - 60) return;

      ejecutado = true;

      const wrap = document.createElement('div');
      wrap.setAttribute('aria-hidden', 'true');
      wrap.style.cssText = 'position:fixed;z-index:61;pointer-events:none;transition:transform 950ms cubic-bezier(.22,1,.36,1),opacity 400ms ease;opacity:0;left:0;top:0;display:flex;align-items:flex-start;gap:6px;';
      wrap.innerHTML = `
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" style="flex-shrink:0;filter:drop-shadow(0 2px 4px rgba(0,0,0,.28));">
          <path d="M5 3L19 12L12 13.5L9 20L5 3Z" fill="#1e293b" stroke="#ffffff" stroke-width="1.6" stroke-linejoin="round"/>
        </svg>
        <span style="margin-top:6px;background:#1e293b;color:#ffffff;font-size:11px;font-weight:700;padding:5px 10px;border-radius:9999px;white-space:nowrap;box-shadow:0 6px 16px rgba(15,23,42,.22);border:1px solid rgba(255,255,255,.15);">
          Haz clic en una tarjeta para filtrar
        </span>`;
      document.body.appendChild(wrap);

      const startX = Math.min(window.innerWidth - 220, rect.right + 40);
      const startY = Math.min(window.innerHeight - 50, rect.bottom + 32);
      const endX = rect.left + rect.width * 0.48;
      const endY = rect.top + rect.height * 0.52;

      wrap.style.transform = `translate(${startX}px, ${startY}px)`;

      const limpiar = () => {
        card.classList.remove('ring-2', 'ring-copgreen-600/70');
        wrap.remove();
      };
      const cancelar = () => { limpiar(); window.removeEventListener('pointerdown', cancelar); };
      window.addEventListener('pointerdown', cancelar, { once: true });

      requestAnimationFrame(() => {
        wrap.style.opacity = '1';
        requestAnimationFrame(() => {
          wrap.style.transform = `translate(${endX}px, ${endY}px)`;
        });
      });

      setTimeout(() => {
        if (!wrap.isConnected) return;
        card.classList.add('ring-2', 'ring-copgreen-600/70');
        const rip = document.createElement('div');
        rip.className = 'dg-ghost-ripple';
        rip.style.left = `${endX - 9}px`;
        rip.style.top = `${endY - 9}px`;
        document.body.appendChild(rip);
        setTimeout(() => rip.remove(), 700);
      }, 980);

      setTimeout(() => {
        if (!wrap.isConnected) return;
        wrap.style.opacity = '0';
        setTimeout(limpiar, 420);
      }, 4400);
    };

    const obs = new MutationObserver(() => { if (!ejecutado) setTimeout(intentar, 450); });
    obs.observe(cont, { childList: true });
    setTimeout(intentar, 800);
  }

  const init = () => {
    inyectarEstilosFilas();
    configurarDrillDown();
    configurarBotonSubir();
    acoplarBarraFiltros();
    lanzarGuiaCursorTarjetas();
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
