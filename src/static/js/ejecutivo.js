// ================= DASHBOARD EJECUTIVO GERENCIAL =================
    let ejCharts = {};
    let ejFiltrosInicializados = false;
    let ejUltimoPayload = null;
    let ejDebounceTimer = null;
    let ejMapaCiudadesZona = {};
    let ejTodasCiudades = [];

            const ejDataLabelsPlugin = {
      id: 'ejDataLabelsPlugin',
      afterDatasetsDraw(chart) {
        const { ctx, config } = chart;
        const tipo = config.type;
        ctx.save();
        ctx.font = 'bold 11px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';

        if (tipo === 'doughnut') {
          const ds = chart.data.datasets[0];
          const meta = chart.getDatasetMeta(0);
          const tot = (ds.data || []).reduce((a, b) => a + Number(b || 0), 0);
          meta.data.forEach((arc, idx) => {
            const val = Number(ds.data[idx] || 0);
            if (val <= 0 || tot <= 0) return;
            const pos = arc.tooltipPosition();
            const pct = ((val / tot) * 100).toFixed(1).replace('.', ',') + '%';
            ctx.fillStyle = idx === 0 ? '#ffffff' : '#14532d';
            ctx.fillText(pct, pos.x, pos.y);
          });
          ctx.restore();
          return;
        }

        const isStacked = Boolean(chart.options?.scales?.x?.stacked);
        chart.data.datasets.forEach((ds, dsIdx) => {
          const meta = chart.getDatasetMeta(dsIdx);
          if (meta.hidden) return;
          meta.data.forEach((bar, i) => {
            const val = Number(ds.data[i] || 0);
            if (Math.abs(val) < 0.05) return;
            const txt = Number.isInteger(val)
              ? val.toLocaleString('es-CO')
              : val.toLocaleString('es-CO', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
            if (isStacked && dsIdx === 0) {
              ctx.fillStyle = '#ffffff';
              ctx.fillText(txt, bar.x, bar.y + (bar.height / 2));
            } else {
              ctx.fillStyle = '#1e293b';
              const yPos = val >= 0 ? Math.max(bar.y - 9, 10) : bar.y + 11;
              ctx.fillText(txt, bar.x, yPos);
            }
          });
        });
        ctx.restore();
      }
    };

    function _gradCop(ctxId, cTop, cBot) {
      const el = document.getElementById(ctxId);
      if (!el) return cTop;
      const g = el.getContext('2d').createLinearGradient(0, 0, 0, 240);
      g.addColorStop(0, cTop);
      g.addColorStop(1, cBot);
      return g;
    }

function _fmtNum(v, dec = 1) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return 'N/A';
      return Number(v).toLocaleString('es-CO', { minimumFractionDigits: dec, maximumFractionDigits: dec });
    }
    function _fmtSigned(v, dec = 1) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return 'N/A';
      const n = Number(v);
      return `${n > 0 ? '+' : ''}${_fmtNum(n, dec)}`;
    }
    function _fmtPct(v, signed = true) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return 'N/A';
      const n = Number(v);
      const sign = signed && n > 0 ? '+' : '';
      return `${sign}${n.toFixed(1).replace('.', ',')}%`;
    }
    function _fmtFormatoLabel(fmt) {
      const s = String(fmt || '').trim().toLowerCase();
      if (s === 'autoservicio') return 'Autoservicio';
      if (s === 'tradicional') return 'Tradicional';
      if (s === 'basico' || s === 'básico') return 'Básico';
      return fmt || 'Sin clasificar';
    }
    function _ejQs() {
      return new URLSearchParams({
        zona: document.getElementById('ej-f-zona')?.value || 'TODAS',
        ciudad: document.getElementById('ej-f-ciudad')?.value || 'TODAS',
        formato: document.getElementById('ej-f-formato')?.value || 'TODOS',
        escenario: document.getElementById('ej-f-escenario')?.value || 'ppto',
        componente: document.getElementById('ej-f-componente')?.value || 'total',
        estado_desviacion: document.getElementById('ej-f-desv')?.value || 'todos',
        tienda: document.getElementById('ej-f-tienda')?.value || '',
        umbral_spn_pct: document.getElementById('ej-u-spn')?.value || '12',
      });
    }
    function debouncedCargarEjecutivo() {
      clearTimeout(ejDebounceTimer);
      ejDebounceTimer = setTimeout(() => cargarDashboardEjecutivo(), 280);
    }
    function _repoblarCiudadesEjecutivo(zonaSel) {
      const cSel = document.getElementById('ej-f-ciudad');
      if (!cSel) return;
      const lista = (zonaSel && zonaSel !== 'TODAS' && ejMapaCiudadesZona[zonaSel]) ? ejMapaCiudadesZona[zonaSel] : ejTodasCiudades;
      cSel.innerHTML = '<option value="TODAS">Ciudad: Todas</option>';
      lista.forEach(c => { const o = document.createElement('option'); o.value = c; o.textContent = c; cSel.appendChild(o); });
    }
    function onCambioZonaEjecutivo() {
      _repoblarCiudadesEjecutivo(document.getElementById('ej-f-zona')?.value || 'TODAS');
      cargarDashboardEjecutivo();
    }
    function resetFiltrosEjecutivo() {
      document.getElementById('ej-f-zona').value = 'TODAS';
      _repoblarCiudadesEjecutivo('TODAS');
      document.getElementById('ej-f-ciudad').value = 'TODAS';
      document.getElementById('ej-f-formato').value = 'TODOS';
      document.getElementById('ej-f-escenario').value = 'ppto';
      document.getElementById('ej-f-componente').value = 'total';
      document.getElementById('ej-f-desv').value = 'todos';
      document.getElementById('ej-f-tienda').value = '';
      document.getElementById('ej-u-spn').value = '12';
      cargarDashboardEjecutivo();
    }
    async function exportarCsvEjecutivo() {
      try {
        const qs = _ejQs();
        qs.set('exportar_todo', 'true');
        const resp = await fetch(`/api/dashboard/ejecutivo?${qs.toString()}`);
        if (!resp.ok) return;
        const fullData = await resp.json();
        const filas = fullData?.tiendas || [];
        if (!filas.length) return;
        const headers = ['cod', 'pdv', 'zona', 'ciudad', 'formato', 'e1_total', 'e2_total', 'e3_fija', 'e3_spn', 'e3_total', 'real_fija', 'real_spn', 'real_total', 'diff_real_vs_e3', 'diff_pct', 'pct_spn'];
        const lines = [headers.join(',')];
        filas.forEach(r => lines.push(headers.map(h => JSON.stringify(r[h] ?? '')).join(',')));
        const bom = String.fromCharCode(0xFEFF);
        const sep = String.fromCharCode(10);
        const blob = new Blob([bom + lines.join(sep)], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = 'dashboard_ejecutivo_planta.csv'; a.click();
        URL.revokeObjectURL(url);
      } catch (err) { console.error('Error exportando CSV:', err); }
    }
    async function seleccionarTiendaEjecutivo(cod) {
      const box = document.getElementById('ej-detalle-tienda');
      if (!box) return;
      const pools = [
        ...(ejUltimoPayload?.tiendas || []),
        ...(ejUltimoPayload?.rankings?.excedentes || []),
        ...(ejUltimoPayload?.rankings?.deficits || []),
        ...(ejUltimoPayload?.rankings?.top_spn || []),
        ...(ejUltimoPayload?.rankings?.top_diff_escenarios || []),
      ];
      let r = pools.find(x => String(x.cod).trim() === String(cod).trim());
      if (!r && cod) {
        try {
          const resp = await fetch(`/api/dashboard/ejecutivo?tienda=${encodeURIComponent(String(cod).trim())}`);
          if (resp.ok) {
            const sub = await resp.json();
            r = (sub?.tiendas || []).find(x => String(x.cod).trim() === String(cod).trim()) || (sub?.tiendas || [])[0];
          }
        } catch (err) { console.error(err); }
      }
      if (!r) {
        box.innerHTML = '<div class="text-slate-400">Selecciona una tienda en los rankings para ver su ficha.</div>';
        return;
      }
      box.innerHTML = `
        <div class="space-y-2">
          <div><div class="font-bold text-slate-900 text-sm">${r.pdv} <span class="text-xs font-normal text-slate-500">(${r.cod})</span></div>
          <div class="text-slate-600">${r.zona} · ${r.ciudad} · <b>${_fmtFormatoLabel(r.formato)}</b></div></div>
          <div class="grid grid-cols-2 gap-2">
            <div class="bg-emerald-50/70 p-2 rounded-lg">Esc. 1 PPTO: <b>${_fmtNum(r.e1_total)}</b></div>
            <div class="bg-emerald-50/70 p-2 rounded-lg">Esc. 2 12M: <b>${_fmtNum(r.e2_total)}</b></div>
            <div class="bg-copgreen-50 p-2 rounded-lg border border-copgreen-200">Esc. 3 Def.: <b>${_fmtNum(r.e3_total)}</b><br><span class="text-[10px] text-slate-600">Fija ${_fmtNum(r.e3_fija)} · SPN ${_fmtNum(r.e3_spn)}</span></div>
            <div class="bg-slate-100 p-2 rounded-lg">Real Op.: <b>${_fmtNum(r.real_total)}</b><br><span class="text-[10px] text-slate-600">Dif: <b>${_fmtSigned(r.diff_real_vs_e3)}</b></span></div>
          </div>
          <div class="text-[11px] text-slate-500 pt-1 border-t border-slate-100">Venta PPTO mes: $${_fmtNum(r.vta_ppto_mes / 1e6, 1)}M · Venta Real mes: $${_fmtNum(r.vta_real_mes / 1e6, 1)}M</div>
        </div>`;
    }
    async function cargarDashboardEjecutivo() {
      try {
        const resp = await fetch(`/api/dashboard/ejecutivo?${_ejQs().toString()}`);
        if (!resp.ok) return;
        const d = await resp.json();
        ejUltimoPayload = d;
        if (!ejFiltrosInicializados && d.meta?.filtros_disponibles) {
          const fd = d.meta.filtros_disponibles;
          const zSel = document.getElementById('ej-f-zona');
          (fd.zonas || []).forEach(z => { const o = document.createElement('option'); o.value = z; o.textContent = z; zSel.appendChild(o); });
          const fSel = document.getElementById('ej-f-formato');
          (fd.formatos || []).forEach(f => { const o = document.createElement('option'); o.value = f; o.textContent = _fmtFormatoLabel(f); fSel.appendChild(o); });
          ejTodasCiudades = fd.ciudades || [];
          ejMapaCiudadesZona = fd.ciudades_por_zona || {};
          _repoblarCiudadesEjecutivo(document.getElementById('ej-f-zona')?.value || 'TODAS');
          ejFiltrosInicializados = true;
        }
        const k = d.kpis;
        const escCorto = (d.meta?.escenario_label || 'Esc. 3').split('·')[0].trim();
        const desvSel = Number(k.real_seleccionado || 0) - Number(k.ppto_seleccionado || 0);
        const desvSelPct = (k.ppto_seleccionado && Math.abs(k.ppto_seleccionado) > 1e-9) ? (desvSel / k.ppto_seleccionado) * 100.0 : null;
        const cumpSelPct = (k.ppto_seleccionado && Math.abs(k.ppto_seleccionado) > 1e-9) ? (k.real_seleccionado / k.ppto_seleccionado) * 100.0 : null;
        const badge = document.getElementById('ej-estado-global');
        if (desvSel > 0.05) {
          badge.className = 'text-xs font-bold px-3 py-1 rounded-full bg-amber-100 text-amber-900';
          badge.textContent = `Excedente (${_fmtSigned(desvSel)} pers. en el ${escCorto})`;
        } else if (desvSel < -0.05) {
          badge.className = 'text-xs font-bold px-3 py-1 rounded-full bg-rose-100 text-rose-900';
          badge.textContent = `Déficit (${_fmtSigned(desvSel)} pers. en el ${escCorto})`;
        } else {
          badge.className = 'text-xs font-bold px-3 py-1 rounded-full bg-emerald-100 text-emerald-900';
          badge.textContent = `Equilibrio (vs. ${escCorto})`;
        }
        const titPr = document.getElementById('ej-tit-ppto-real');
        if (titPr) titPr.textContent = `${escCorto} vs. Planta Real Operativa`;
        const compKey = (d.meta && d.meta.componente_activo) || 'total';
        const realComp = Number(k[`real_${compKey}`] ?? k.real_total ?? 0);
        const e1Comp = Number(k[`e1_${compKey}`] ?? k.e1_total ?? 0);
        const e2Comp = Number(k[`e2_${compKey}`] ?? k.e2_total ?? 0);
        const e3Comp = Number(k[`e3_${compKey}`] ?? k.e3_total ?? 0);
        const calcDesv = (realVal, baseVal) => {
          const abs = realVal - baseVal;
          const pct = baseVal > 0 ? (abs / baseVal) * 100 : 0;
          const cump = baseVal > 0 ? (realVal / baseVal) * 100 : 0;
          return { abs, pct, cump };
        };
        const d3 = calcDesv(realComp, e3Comp);
        const d1 = calcDesv(realComp, e1Comp);
        const d2 = calcDesv(realComp, e2Comp);

        const prodPpto = k.e1_fija > 0 ? (k.venta_ppto_mes / k.e1_fija) : 0;
        const prodVta12 = k.e2_fija > 0 ? (k.venta_real_mes / k.e2_fija) : 0;
        const varSugVsReal = Number(k.e3_fija || 0) - Number(k.real_fija || 0);

        document.getElementById('ej-m1-kpis').innerHTML = `
          <!-- FILA 1: Escenarios de Planta -->
          <div class="grid grid-cols-1 md:grid-cols-3 gap-3.5">
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-copgreen-600">
              <div class="text-[11px] font-bold text-copgreen-700 uppercase">Escenario (Base PPTO Ventas)</div>
              <div class="text-2xl font-extrabold text-slate-900 mt-1">${Math.round(k.e1_fija).toLocaleString()} pers.</div>
              <div class="text-xs text-slate-500 mt-1">Venta PPTO: $${Math.round(k.venta_ppto_mes).toLocaleString()}/mes · Prod: $${_fmtNum(prodPpto, 1)}/pers</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-teal-600">
              <div class="text-[11px] font-bold text-teal-700 uppercase">Escenario Operativo (Venta Real 12M)</div>
              <div class="text-2xl font-extrabold text-slate-900 mt-1">${Math.round(k.e2_fija).toLocaleString()} pers.</div>
              <div class="text-xs text-slate-500 mt-1">Venta 12M: $${Math.round(k.venta_real_mes).toLocaleString()}/mes · Prod: $${_fmtNum(prodVta12, 1)}/pers</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-emerald-700">
              <div class="text-[11px] font-bold text-emerald-800 uppercase">Escenario Análisis Sugerido</div>
              <div class="text-2xl font-extrabold text-slate-900 mt-1">${Math.round(k.e3_fija).toLocaleString()} pers.</div>
              <div class="text-xs text-slate-500 mt-1">Planta Real Hoy: ${Math.round(k.real_fija).toLocaleString()} pers. · Var: ${varSugVsReal >= 0 ? '+' : ''}${varSugVsReal.toFixed(1)} pers.</div>
            </div>
          </div>

          <!-- FILA 2: Desviaciones vs. Escenarios -->
          <div class="grid grid-cols-1 md:grid-cols-3 gap-3.5">
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-copgreen-700">
              <div class="text-[11px] font-bold text-slate-600 uppercase">Desviación vs. Escenario 1</div>
              <div class="text-xl font-extrabold text-copgreen-900 mt-1">${_fmtSigned(d1.abs)} <span class="text-xs font-semibold">(${_fmtPct(d1.pct)})</span></div>
              <div class="text-xs text-slate-500 mt-1">Cumplimiento: ${_fmtPct(d1.cump, false)} · Real: ${_fmtNum(realComp)} vs Esc. 1: ${_fmtNum(e1Comp)}</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-teal-700">
              <div class="text-[11px] font-bold text-slate-600 uppercase">Desviación vs. Escenario 2</div>
              <div class="text-xl font-extrabold text-teal-900 mt-1">${_fmtSigned(d2.abs)} <span class="text-xs font-semibold">(${_fmtPct(d2.pct)})</span></div>
              <div class="text-xs text-slate-500 mt-1">Cumplimiento: ${_fmtPct(d2.cump, false)} · Real: ${_fmtNum(realComp)} vs Esc. 2: ${_fmtNum(e2Comp)}</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-amber-600">
              <div class="text-[11px] font-bold text-slate-600 uppercase">Desviación vs. Escenario 3</div>
              <div class="text-xl font-extrabold text-amber-800 mt-1">${_fmtSigned(d3.abs)} <span class="text-xs font-semibold">(${_fmtPct(d3.pct)})</span></div>
              <div class="text-xs text-slate-500 mt-1">Cumplimiento: ${_fmtPct(d3.cump, false)} · Real: ${_fmtNum(realComp)} vs Esc. 3: ${_fmtNum(e3Comp)}</div>
            </div>
          </div>

          <!-- FILA 3: Referencias de Venta Promedio Mensual -->
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-indigo-600">
              <div class="text-[11px] font-bold text-indigo-700 uppercase">PPTO Venta Prom Mes (Referencia)</div>
              <div class="text-xl font-extrabold text-indigo-950 mt-1">$${Math.round(k.venta_ppto_mes || 0).toLocaleString()}</div>
              <div class="text-xs text-slate-500 mt-1">Equivalente: $${_fmtNum((k.venta_ppto_mes || 0) / 1e6, 1)}M / mes</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-sky-600">
              <div class="text-[11px] font-bold text-sky-700 uppercase">Venta Prom Mes (12 M)</div>
              <div class="text-xl font-extrabold text-slate-900 mt-1">$${Math.round(k.venta_real_mes || 0).toLocaleString()}</div>
              <div class="text-xs text-slate-500 mt-1">Equivalente: $${_fmtNum((k.venta_real_mes || 0) / 1e6, 1)}M / mes</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-violet-600">
              <div class="text-[11px] font-bold text-violet-700 uppercase">Venta Prom Mes (6 M)</div>
              <div class="text-xl font-extrabold text-slate-900 mt-1">$${Math.round(k.venta_ultimos_6m || 0).toLocaleString()}</div>
              <div class="text-xs text-slate-500 mt-1">Equivalente: $${_fmtNum((k.venta_ultimos_6m || 0) / 1e6, 1)}M / mes</div>
            </div>
            <div class="bg-white p-4 rounded-xl shadow-sm border border-slate-200 border-l-4 border-l-fuchsia-600">
              <div class="text-[11px] font-bold text-fuchsia-700 uppercase">Venta Prom Mes (2 M)</div>
              <div class="text-xl font-extrabold text-slate-900 mt-1">$${Math.round(k.venta_ultimos_2m || 0).toLocaleString()}</div>
              <div class="text-xs text-slate-500 mt-1">Equivalente: $${_fmtNum((k.venta_ultimos_2m || 0) / 1e6, 1)}M / mes</div>
            </div>
          </div>`;
        Object.values(ejCharts).forEach(ch => ch && ch.destroy());
        ejCharts = {};
        const _ejHoverPtr = (event, elements) => {
          if (event?.native?.target) event.native.target.style.cursor = elements.length ? 'pointer' : 'default';
        };
        const _ejToggleFiltro = (idSel, valor, valorDefault) => {
          const sel = document.getElementById(idSel);
          if (!sel || !valor) return;
          sel.value = (sel.value === valor) ? valorDefault : valor;
          cargarDashboardEjecutivo();
        };
        const esc = d.escenarios || [];
        ejCharts.esc = new Chart(document.getElementById('ej-c-escenarios'), {
          type: 'bar',
          data: { labels: ['Esc. 1 PPTO', 'Esc. 2 12M', 'Esc. 3 Def.'], datasets: [{ label: 'Fija', data: esc.map(x => x.fija), backgroundColor: _gradCop('ej-c-escenarios', '#6AA84F', '#558B2F'), borderColor: '#38761D', borderWidth: 1, borderRadius: 5 }, { label: 'SPN', data: esc.map(x => x.spn), backgroundColor: _gradCop('ej-c-escenarios', '#D9EAD3', '#C6E0B4'), borderColor: '#6AA84F', borderWidth: 1, borderRadius: 5 }] },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            onHover: _ejHoverPtr,
            onClick: (_e, elements) => {
              if (!elements.length) return;
              const vals = ['sug_ppto', 'vtar', 'ppto'];
              _ejToggleFiltro('ej-f-escenario', vals[elements[0].index], 'ppto');
            },
            plugins: {
              legend: {
                position: 'top',
                onClick: (_e, item) => {
                  const comps = ['fija', 'spn'];
                  _ejToggleFiltro('ej-f-componente', comps[item.datasetIndex], 'total');
                }
              }
            },
            scales: { x: { stacked: true }, y: { stacked: true, grace: '12%' } }
          }, plugins: [ejDataLabelsPlugin]
        });
        ejCharts.comp = new Chart(document.getElementById('ej-c-composicion'), {
          type: 'doughnut',
          data: {
            labels: ['Planta Fija Def.', 'SPN Requerido Def.'],
            datasets: [{
              data: [k.e3_fija, k.e3_spn],
              backgroundColor: ['#6AA84F', '#D9EAD3'],
              borderColor: '#ffffff',
              borderWidth: 2,
              hoverOffset: 6
            }]
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '52%',
            layout: { padding: { top: 22, bottom: 10, left: 32, right: 32 } },
            onHover: _ejHoverPtr,
            onClick: (_e, elements) => {
              if (!elements.length) return;
              const comps = ['fija', 'spn'];
              _ejToggleFiltro('ej-f-componente', comps[elements[0].index], 'total');
            },
            plugins: {
              legend: {
                position: 'bottom',
                labels: { boxWidth: 12, padding: 14, font: { size: 11, weight: '600' } },
                onClick: (_e, item) => {
                  const comps = ['fija', 'spn'];
                  _ejToggleFiltro('ej-f-componente', comps[item.index], 'total');
                }
              }
            }
          },
          plugins: [{
            id: 'ejCompCalloutLabels',
            afterDatasetsDraw(chart) {
              const { ctx } = chart;
              const ds = chart.data.datasets[0];
              const meta = chart.getDatasetMeta(0);
              const tot = (ds.data || []).reduce((a, b) => a + Number(b || 0), 0);
              if (!tot) return;
              ctx.save();
              ctx.font = 'bold 11px sans-serif';
              ctx.textBaseline = 'middle';
              meta.data.forEach((arc, i) => {
                const val = Number(ds.data[i] || 0);
                if (val <= 0) return;
                const pct = ((val / tot) * 100).toFixed(1).replace('.', ',') + '%';
                const angle = (arc.startAngle + arc.endAngle) / 2;
                const cos = Math.cos(angle);
                const sin = Math.sin(angle);
                const r0 = arc.outerRadius;
                const r1 = r0 + 12;
                const x0 = arc.x + cos * r0;
                const y0 = arc.y + sin * r0;
                const x1 = arc.x + cos * r1;
                const y1 = arc.y + sin * r1;
                const isRight = cos >= 0;
                const x2 = x1 + (isRight ? 12 : -12);

                ctx.beginPath();
                ctx.moveTo(x0, y0);
                ctx.lineTo(x1, y1);
                ctx.lineTo(x2, y1);
                ctx.strokeStyle = '#38761D';
                ctx.lineWidth = 1.1;
                ctx.stroke();

                ctx.fillStyle = '#1e293b';
                ctx.textAlign = isRight ? 'left' : 'right';
                ctx.fillText(pct, x2 + (isRight ? 4 : -4), y1);
              });
              ctx.restore();
            }
          }]
        });
        ejCharts.pr = new Chart(document.getElementById('ej-c-ppto-real'), {
          type: 'bar',
          data: { labels: [escCorto, 'Planta Real Op.'], datasets: [{ label: 'Personas', data: [k.ppto_seleccionado, k.real_seleccionado], backgroundColor: [_gradCop('ej-c-ppto-real', '#D9EAD3', '#C6E0B4'), _gradCop('ej-c-ppto-real', '#6AA84F', '#558B2F')], borderColor: ['#6AA84F', '#38761D'], borderWidth: 1, borderRadius: 6 }] },
          options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { grace: '14%' } } }, plugins: [ejDataLabelsPlugin]
        });
        const cd = d.conteo_desviacion || { deficit: 0, equilibrio: 0, excedente: 0 };
        document.getElementById('ej-m3-resumen').innerHTML = `<div class="p-2 rounded-lg bg-amber-50 text-amber-900 cursor-pointer hover:ring-2 hover:ring-amber-400 transition" onclick="const s=document.getElementById('ej-f-desv'); if(s){s.value=s.value==='deficit'?'todos':'deficit'; cargarDashboardEjecutivo();}"><b>Déficit</b><br>${cd.deficit} PDVs</div><div class="p-2 rounded-lg bg-emerald-50 text-emerald-900 cursor-pointer hover:ring-2 hover:ring-emerald-400 transition" onclick="const s=document.getElementById('ej-f-desv'); if(s){s.value=s.value==='equilibrio'?'todos':'equilibrio'; cargarDashboardEjecutivo();}"><b>Equilibrio</b><br>${cd.equilibrio} PDVs</div><div class="p-2 rounded-lg bg-rose-50 text-rose-900 cursor-pointer hover:ring-2 hover:ring-rose-400 transition" onclick="const s=document.getElementById('ej-f-desv'); if(s){s.value=s.value==='excedente'?'todos':'excedente'; cargarDashboardEjecutivo();}"><b>Excedente</b><br>${cd.excedente} PDVs</div>`;
        document.getElementById('ej-m3-exc').innerHTML = (d.rankings?.excedentes || []).slice(0, 5).map(t => `<div class="py-1 flex justify-between cursor-pointer hover:bg-slate-50" onclick="seleccionarTiendaEjecutivo('${t.cod}')"><span class="truncate pr-2">${t.pdv}</span><span class="font-bold text-rose-700">${_fmtSigned(t.diff_real_vs_e3)}</span></div>`).join('') || '<div class="py-2 text-slate-400">Sin excedentes</div>';
        document.getElementById('ej-m3-def').innerHTML = (d.rankings?.deficits || []).slice(0, 5).map(t => `<div class="py-1 flex justify-between cursor-pointer hover:bg-slate-50" onclick="seleccionarTiendaEjecutivo('${t.cod}')"><span class="truncate pr-2">${t.pdv}</span><span class="font-bold text-amber-800">${_fmtSigned(t.diff_real_vs_e3)}</span></div>`).join('') || '<div class="py-2 text-slate-400">Sin déficits</div>';
        const difSpn = Number(k.real_spn || 0) - Number(k.e3_spn || 0);
        document.getElementById('ej-m4-resumen').innerHTML = `<div class="p-2 rounded-lg bg-blue-50 text-copgreen-900"><b>Esc. 1 / Esc. 2</b><br>${_fmtNum(k.e1_spn)} / ${_fmtNum(k.e2_spn)}</div><div class="p-2 rounded-lg bg-amber-50 text-amber-950"><b>Esc. 3 Def.</b><br>${_fmtNum(k.e3_spn)} (${_fmtPct(k.participacion_spn_pct, false)})</div><div class="p-2 rounded-lg bg-emerald-50 text-emerald-950"><b>Real Op. (Dif.)</b><br>${_fmtNum(k.real_spn)} (${_fmtSigned(difSpn)})</div>`;
        document.getElementById('ej-m4-top').innerHTML = (d.rankings?.top_spn || []).slice(0, 5).map(t => `<div class="py-1 flex justify-between cursor-pointer hover:bg-slate-50" onclick="seleccionarTiendaEjecutivo('${t.cod}')"><span class="truncate pr-2">${t.pdv} <span class="text-slate-400">(${t.zona})</span></span><span class="font-bold text-amber-800">${_fmtNum(t.e3_spn, 2)}</span></div>`).join('') || '<div class="py-2 text-slate-400">Sin SPN en filtro</div>';
        const fmts = d.formatos || [];
        ejCharts.fmt = new Chart(document.getElementById('ej-c-formatos'), {
          type: 'bar',
          data: { labels: fmts.map(f => _fmtFormatoLabel(f.formato)), datasets: [{ label: 'Esc. 3 Anál. Sugerido', data: fmts.map(f => f.e3_total), backgroundColor: _gradCop('ej-c-formatos', '#D9EAD3', '#C6E0B4'), borderColor: '#6AA84F', borderWidth: 1, borderRadius: 5 }, { label: 'Planta Real Op.', data: fmts.map(f => f.real_total), backgroundColor: _gradCop('ej-c-formatos', '#6AA84F', '#558B2F'), borderColor: '#38761D', borderWidth: 1, borderRadius: 5 }] },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            onHover: _ejHoverPtr,
            onClick: (_e, elements) => {
              if (!elements.length) return;
              const f = fmts[elements[0].index];
              if (f && f.formato) _ejToggleFiltro('ej-f-formato', f.formato, 'TODOS');
            },
            scales: { y: { grace: '14%' } }
          }, plugins: [ejDataLabelsPlugin]
        });
        document.getElementById('ej-m6-formatos').innerHTML = fmts.map(f => `<tr><td class="p-1.5 font-semibold text-slate-800">${_fmtFormatoLabel(f.formato)}</td><td class="p-1.5 text-right">${f.tiendas}</td><td class="p-1.5 text-right">${_fmtNum(f.prom_tienda, 2)}</td><td class="p-1.5 text-right">${_fmtNum(f.e3_total)}</td><td class="p-1.5 text-right">${_fmtNum(f.real_total)}</td><td class="p-1.5 text-right font-semibold">${_fmtSigned(f.diff_abs)}</td></tr>`).join('');
        const hFmt = (d.hallazgos || []).find(h => h.tipo === 'Formato de Tienda');
        const bloqueFormato = hFmt
          ? `<div class="p-3.5 rounded-lg border border-slate-200 bg-slate-50/70 space-y-1">
               <div class="text-[11px] font-bold uppercase tracking-wide text-copgreen-700">1. Formato de Tienda</div>
               <div class="font-bold text-slate-900">${hFmt.hallazgo}</div>
               <div class="text-slate-700"><b>Evidencia:</b> ${hFmt.evidencia} · <b>Impacto:</b> ${hFmt.impacto}</div>
               <div class="text-blue-900"><b>Acción sugerida:</b> ${hFmt.accion}</div>
             </div>`
          : '';

        const top5Zonas = [...(d.zonas || [])].sort((a, b) => Math.abs(b.diff_abs || 0) - Math.abs(a.diff_abs || 0)).slice(0, 5);
        const bloqueZonas = `
          <div class="p-3.5 rounded-lg border border-slate-200 bg-white space-y-2">
            <div class="flex items-center justify-between">
              <div class="text-[11px] font-bold uppercase tracking-wide text-copgreen-700">2. Top 5 Zonas con Mayor Desviación</div>
              <span class="text-[10px] text-slate-400">Clic en zona para filtrar</span>
            </div>
            <div class="divide-y divide-slate-100">
              ${top5Zonas.length ? top5Zonas.map(z => `
                <div class="py-1.5 flex flex-wrap items-center justify-between gap-2 cursor-pointer hover:bg-slate-50 px-1.5 rounded" data-zona="${z.zona}" onclick="document.getElementById('ej-f-zona').value=this.dataset.zona; onCambioZonaEjecutivo();">
                  <div><span class="font-bold text-slate-800">${z.zona}</span> <span class="text-slate-500">(${z.tiendas} PDVs · Part. ${_fmtPct(z.participacion_pct, false)})</span></div>
                  <div class="text-right">
                    <span class="text-slate-500 mr-2">Real ${_fmtNum(z.real_total)} vs Sug. ${_fmtNum(z.ppto_total)}</span>
                    <span class="font-extrabold ${z.diff_abs > 0 ? 'text-rose-700' : (z.diff_abs < 0 ? 'text-amber-800' : 'text-emerald-700')}">${_fmtSigned(z.diff_abs)}</span>
                  </div>
                </div>`).join('') : '<div class="py-1 text-slate-400">Sin datos de zonas en el filtro actual.</div>'}
            </div>
          </div>`;

        const top5Ciudades = [...(d.ciudades || [])].sort((a, b) => Math.abs(b.diff_abs || 0) - Math.abs(a.diff_abs || 0)).slice(0, 5);
        const bloqueCiudades = `
          <div class="p-3.5 rounded-lg border border-slate-200 bg-white space-y-2">
            <div class="text-[11px] font-bold uppercase tracking-wide text-copgreen-700">3. Top 5 Ciudades con Mayor Desviación</div>
            <div class="divide-y divide-slate-100">
              ${top5Ciudades.length ? top5Ciudades.map(c => `
                <div class="py-1.5 flex flex-wrap items-center justify-between gap-2 px-1.5">
                  <div><span class="font-bold text-slate-800">${c.ciudad}</span> <span class="text-slate-500">(${c.zona} · ${c.tiendas} PDVs)</span></div>
                  <div class="text-right">
                    <span class="text-slate-500 mr-2">Real ${_fmtNum(c.real_total)} vs Sug. ${_fmtNum(c.ppto_total)}</span>
                    <span class="font-extrabold ${c.diff_abs > 0 ? 'text-rose-700' : (c.diff_abs < 0 ? 'text-amber-800' : 'text-emerald-700')}">${_fmtSigned(c.diff_abs)}</span>
                  </div>
                </div>`).join('') : '<div class="py-1 text-slate-400">Sin datos de ciudades en el filtro actual.</div>'}
            </div>
          </div>`;

        const mapaPdvs = new Map();
        [...(d.rankings?.excedentes || []), ...(d.rankings?.deficits || []), ...(d.tiendas || [])].forEach(t => {
          if (t && t.cod != null && !mapaPdvs.has(String(t.cod))) mapaPdvs.set(String(t.cod), t);
        });
        const top5Pdvs = Array.from(mapaPdvs.values())
          .sort((a, b) => Math.abs(Number(b.diff_real_vs_e3 || 0)) - Math.abs(Number(a.diff_real_vs_e3 || 0)))
          .slice(0, 5);
        const bloquePdvs = `
          <div class="p-3.5 rounded-lg border border-slate-200 bg-white space-y-2">
            <div class="text-[11px] font-bold uppercase tracking-wide text-copgreen-700">4. Top 5 Puntos de Venta (PDVs) con Mayor Desviación</div>
            <div class="divide-y divide-slate-100">
              ${top5Pdvs.length ? top5Pdvs.map(t => {
                const dif = Number(t.diff_real_vs_e3 || 0);
                return `
                <div class="py-1.5 flex flex-wrap items-center justify-between gap-2 px-1.5">
                  <div><span class="font-bold text-slate-800">${t.pdv}</span> <span class="text-slate-500">(${t.zona || ''}${t.ciudad ? ' · ' + t.ciudad : ''})</span></div>
                  <div class="text-right">
                    <span class="text-slate-500 mr-2">Real ${_fmtNum(t.real_total)} vs Sug. ${_fmtNum(t.e3_total)}</span>
                    <span class="font-extrabold ${dif > 0 ? 'text-rose-700' : (dif < 0 ? 'text-amber-800' : 'text-emerald-700')}">${_fmtSigned(dif)}</span>
                  </div>
                </div>`;
              }).join('') : '<div class="py-1 text-slate-400">Sin datos de PDVs en el filtro actual.</div>'}
            </div>
          </div>`;

        document.getElementById('ej-hallazgos').innerHTML = `
          ${bloqueFormato}
          <div class="grid grid-cols-1 lg:grid-cols-3 gap-3.5">
            ${bloqueZonas}
            ${bloqueCiudades}
            ${bloquePdvs}
          </div>`;
                const elIntEsc = document.getElementById('ej-int-escenarios');
        if (elIntEsc) {
          const dif31 = Number(k.e3_total || 0) - Number(k.e1_total || 0);
          elIntEsc.innerHTML = `<b>Análisis:</b> El Presupuesto Análisis Sugerido (<b>${_fmtNum(k.e3_total)}</b>) ajusta en <b>${_fmtSigned(dif31)}</b> personas el cálculo automático de ventas (${_fmtNum(k.e1_total)}).`;
        }
        const elIntComp = document.getElementById('ej-int-composicion');
        if (elIntComp) {
          elIntComp.innerHTML = `<b>Análisis:</b> La planta fija concentra <b>${_fmtNum(k.e3_fija)}</b> cargos y el respaldo móvil SPN <b>${_fmtNum(k.e3_spn)}</b> (<b>${_fmtPct(k.participacion_spn_pct, false)}</b> del total).`;
        }
        const elIntPr = document.getElementById('ej-int-ppto-real');
        if (elIntPr) {
          const estTxt = desvSel > 0.05 ? 'excedente' : (desvSel < -0.05 ? 'déficit' : 'equilibrio');
          elIntPr.innerHTML = `<b>Análisis:</b> Operación real en <b>${_fmtNum(k.real_seleccionado)}</b> vs. <b>${_fmtNum(k.ppto_seleccionado)}</b> (${escCorto}), con <b>${estTxt}</b> de <b>${_fmtSigned(desvSel)}</b> (${_fmtPct(desvSelPct)}).`;
        }
        const elIntFmt = document.getElementById('ej-int-formatos');
        if (elIntFmt && fmts.length) {
          const topF = fmts[0];
          elIntFmt.innerHTML = `<b>Análisis:</b> <b>${_fmtFormatoLabel(topF.formato)}</b> lidera con <b>${_fmtNum(topF.e3_total)}</b> presupuestados (${_fmtNum(topF.prom_tienda, 2)}/PDV) y brecha real de <b>${_fmtSigned(topF.diff_abs)}</b>.`;
        }
      } catch (e) { console.error('Error cargando dashboard ejecutivo:', e); }
    }
  
    async function actualizarNovedadesPestanas() {
      try {
        const resp = await fetch('/api/dashboard/ejecutivo?tienda=__SIN_FILTRO_NOV__');
        if (!resp.ok) return;
        const d = await resp.json();
        const nov = d.novedades_medicas || { fija: 0, spn: 0, total: 0 };
        const elVal = document.getElementById('matriz-val-novedades');
        const elSub = document.getElementById('matriz-sub-novedades');
        if (elVal) elVal.textContent = Number(nov.total).toLocaleString('es-CO');
        if (elSub) elSub.textContent = `Fija: ${nov.fija} · SPN: ${nov.spn}`;
        const elEj = document.getElementById('ej-badge-novedades');
        if (elEj) elEj.textContent = `Novedades médicas: ${nov.total} (Fija: ${nov.fija} · SPN: ${nov.spn})`;
      } catch (e) { console.error('Error cargando novedades médicas:', e); }
    }
    document.addEventListener('DOMContentLoaded', actualizarNovedadesPestanas);

  
    /* INIT_DEFAULT_EJECUTIVO */
    document.addEventListener('DOMContentLoaded', () => {
      if (typeof switchTab === 'function') {
        switchTab('ejecutivo');
      } else if (typeof cargarDashboardEjecutivo === 'function') {
        cargarDashboardEjecutivo();
      }
    });
