// ===================================================================
    // MODAL CRUD DUAL (ADOPCIÓN DE ESCENARIO PPTO / VENTA O PERSONALIZADO)
    // ===================================================================
    function abrirModalCRUD(idx) {
      const p = currentPDVs[idx];
      if (!p) return;
      pdvActivoModal = p;
      const tieneAjuste = p.ajuste_manual !== '' && p.ajuste_manual !== null;

      document.getElementById('mdl-cod').innerText = `CÓD. ${p.cod_contable} | COM. ${p.cod_com}`;
      document.getElementById('mdl-nombre').innerText = p.punto_de_venta;
      document.getElementById('mdl-ubicacion').innerText = `${p.ciudad} · ${p.zona} · SPN: ${p.municipios_comparten_spn || p.ciudad}`;
      document.getElementById('mdl-formato').innerText = `${p.unidad_negocio} ${p.servicio_24h === 'SI' ? '(24H)' : ''}`;
      document.getElementById('mdl-vta-ppto').innerText = '$' + Math.round(Number(p.ppto_vta_total_mes || 0)).toLocaleString();
      document.getElementById('mdl-vta-real').innerText = '$' + Math.round(Number(p.vta_real_prom_mes || 0)).toLocaleString();
      document.getElementById('mdl-vta-6m').innerText = '$' + Math.round(Number(p.vta_prom_ultimos_6m || 0)).toLocaleString();
      document.getElementById('mdl-vta-2m').innerText = '$' + Math.round(Number(p.vta_prom_ultimos_2m || 0)).toLocaleString();

      document.getElementById('mdl-ref-real').innerText = p.planta_real_sin_medicos;
      document.getElementById('mdl-ref-real-cargos').innerText = `Ad:${p.real_admon} Sb:${p.real_subadmon} As:${p.real_asesor} Ax:${p.real_auxiliar}`;
      document.getElementById('mdl-ref-ppto').innerText = p.planta_calc_ppto;
      document.getElementById('mdl-ref-vtar').innerText = p.planta_calc_vtar;

      document.getElementById('mdl-tendencia-pill').innerHTML =
        `Tendencia 6M: ${badgeTendencia(p.tendencia_6m_pct)} &nbsp;|&nbsp; PROM 2M: ${badgeTendencia(p.impulso_2m_pct)}`;

      document.getElementById('mdl-real-adm').innerText = `Real: ${p.real_admon} | PPTO: ${p.sug_ppto_admon} | Vta: ${p.sug_vtar_admon}`;
      document.getElementById('mdl-real-sub').innerText = `Real: ${p.real_subadmon} | PPTO: ${p.sug_ppto_subadmon} | Vta: ${p.sug_vtar_subadmon}`;
      document.getElementById('mdl-real-ase').innerText = `Real: ${p.real_asesor} | PPTO: ${p.sug_ppto_asesor} | Vta: ${p.sug_vtar_asesor}`;
      document.getElementById('mdl-real-aux').innerText = `Real: ${p.real_auxiliar} | PPTO: ${p.sug_ppto_auxiliar} | Vta: ${p.sug_vtar_auxiliar}`;

      // Si estamos en la pestaña 'ventas' y no tiene ajuste manual previo, precargar cargos de ventas; si no, los de PPTO/aprobados
      const pref = 'ppto';
      document.getElementById('inp-cargo-adm').value = Number(p[`${pref}_admon`] || 0);
      document.getElementById('inp-cargo-sub').value = Number(p[`${pref}_subadmon`] || 0);
      document.getElementById('inp-cargo-ase').value = Number(p[`${pref}_asesor`] || 0);
      document.getElementById('inp-cargo-aux').value = Number(p[`${pref}_auxiliar`] || 0);
      document.getElementById('inp-observacion').value = p.observacion || '';

      document.getElementById('btn-eliminar-ajuste').classList.toggle('hidden', !tieneAjuste);
      recalcularTotalModal();

      const modal = document.getElementById('modal-crud');
      modal.classList.remove('hidden');
      modal.classList.add('flex');
    }

    function adoptarEscenarioEnModal(origen) {
      if (!pdvActivoModal) return;
      const pref = origen === 'VTAR' ? 'sug_vtar' : 'sug_ppto';
      document.getElementById('inp-cargo-adm').value = Number(pdvActivoModal[`${pref}_admon`] || 0);
      document.getElementById('inp-cargo-sub').value = Number(pdvActivoModal[`${pref}_subadmon`] || 0);
      document.getElementById('inp-cargo-ase').value = Number(pdvActivoModal[`${pref}_asesor`] || 0);
      document.getElementById('inp-cargo-aux').value = Number(pdvActivoModal[`${pref}_auxiliar`] || 0);
      document.getElementById('inp-observacion').value = origen === 'VTAR'
        ? 'Decisión Gerencial: Se adopta planta óptima por Venta Real 12M'
        : 'Decisión Gerencial: Se adopta planta sugerida por PPTO de Ventas';
      recalcularTotalModal();
    }

    function cerrarModalCRUD() {
      const modal = document.getElementById('modal-crud');
      modal.classList.add('hidden');
      modal.classList.remove('flex');
      pdvActivoModal = null;
    }

    function stepCargo(clave, delta) {
      const inp = document.getElementById(`inp-cargo-${clave}`);
      inp.value = Math.max(0, parseFloat(inp.value || '0') + delta);
      recalcularTotalModal();
    }

    function recalcularTotalModal() {
      if (!pdvActivoModal) return;
      const adm = parseFloat(document.getElementById('inp-cargo-adm').value || '0');
      const sub = parseFloat(document.getElementById('inp-cargo-sub').value || '0');
      const ase = parseFloat(document.getElementById('inp-cargo-ase').value || '0');
      const aux = parseFloat(document.getElementById('inp-cargo-aux').value || '0');
      const tot = adm + sub + ase + aux;

      document.getElementById('mdl-total-nuevo').innerText = tot.toFixed(1);
      const dReal = tot - Number(pdvActivoModal.planta_real_sin_medicos || 0);
      const dPpto = tot - Number(pdvActivoModal.planta_calc_ppto || 0);
      const dVtar = tot - Number(pdvActivoModal.planta_calc_vtar || 0);
      document.getElementById('mdl-diff-texto').innerText =
        `${dReal >= 0 ? '+' : ''}${dReal.toFixed(1)} vs Real  |  ${dPpto >= 0 ? '+' : ''}${dPpto.toFixed(1)} vs Sug. PPTO  |  ${dVtar >= 0 ? '+' : ''}${dVtar.toFixed(1)} vs Sug. Venta`;
    }

    async function guardarModalCRUD() {
      if (!pdvActivoModal) return;
      const btn = document.getElementById('btn-guardar-modal');
      const txtOrig = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '⏳ Guardando...';

      try {
        const payload = {
          cod_contable: String(pdvActivoModal.cod_contable),
          admon_ajustado: parseFloat(document.getElementById('inp-cargo-adm').value || '0'),
          subadmon_ajustado: parseFloat(document.getElementById('inp-cargo-sub').value || '0'),
          asesor_ajustado: parseFloat(document.getElementById('inp-cargo-ase').value || '0'),
          auxiliar_ajustado: parseFloat(document.getElementById('inp-cargo-aux').value || '0'),
          observacion: document.getElementById('inp-observacion').value.trim() || 'Decisión registrada en Modal Dual',
        };
        const resp = await fetch('/api/ajustes', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload),
        });
        if (resp.ok) {
          const res = await resp.json();
          cerrarModalCRUD();
          mostrarToast(`✅ PDV ${payload.cod_contable}: Planta fijada en ${res.planta_ajustada} trabajadores`);
          await Promise.all([cargarResumenYKPIs(), cargarPDVs(true)]);
        } else {
          alert('No se pudo guardar: ' + (await resp.text()));
        }
      } finally {
        btn.disabled = false;
        btn.innerHTML = txtOrig;
      }
    }

    async function restaurarAutomaticoModal() {
      if (!pdvActivoModal) return;
      const cod = pdvActivoModal.cod_contable;
      await fetch(`/api/ajustes/${encodeURIComponent(cod)}`, { method: 'DELETE' });
      cerrarModalCRUD();
      mostrarToast(`🔄 PDV ${cod}: Restaurado a cálculo automático`);
      await Promise.all([cargarResumenYKPIs(), cargarPDVs(true)]);
    }

    function resetSimulador() {
      document.getElementById('sim-auto').value = parametrosOficiales.meta_autoservicio;
      document.getElementById('sim-trad').value = parametrosOficiales.meta_tradicional;
      document.getElementById('sim-piso').value = Number(parametrosOficiales.planta_minima).toFixed(1);
      document.getElementById('lbl-auto').innerText = '$' + Number(parametrosOficiales.meta_autoservicio).toLocaleString();
      document.getElementById('lbl-trad').innerText = '$' + Number(parametrosOficiales.meta_tradicional).toLocaleString();
      document.getElementById('sim-result').classList.add('hidden');
    }

    async function cargarFormularioParametros() {
      const p = await (await fetch('/api/parametros', { cache: 'no-store' })).json();
      parametrosOficiales = p;
      // Placeholder activo ('Ej: 2026'): el usuario digita el año a procesar
      document.getElementById('prm-anio').value = '';
      document.getElementById('prm-meta-auto').value = p.meta_autoservicio;
      document.getElementById('prm-meta-trad').value = p.meta_tradicional;
      document.getElementById('prm-piso').value = p.planta_minima;
      document.getElementById('prm-umed').value = p.umbral_medio;
      document.getElementById('prm-uent').value = p.umbral_entero;
      document.getElementById('prm-r24').value = p.recargo_24h;
      document.getElementById('prm-consolidar').checked = Boolean(p.consolidar_entero_ciudad);
      const corteVal = (p.corte_ventas_12m || '').trim();
      const [cAnio, cMes] = /^\d{4}-\d{2}$/.test(corteVal) ? corteVal.split('-') : ['', ''];
      const selMes = document.getElementById('prm-corte-mes');
      const selAnio = document.getElementById('prm-corte-anio');
      if (selMes) selMes.value = cMes;
      if (selAnio) selAnio.value = cAnio;
      actualizarPreviewPeriodosVentas();
      document.getElementById('param-fecha-calc').innerText = `Ciclo Activo: ${p.anio_presupuesto}`;
      resetSimulador();
    }

    function _obtenerCorteVentasYM() {
      const m = (document.getElementById('prm-corte-mes')?.value || '').trim();
      const y = (document.getElementById('prm-corte-anio')?.value || '').trim();
      return (m && y) ? `${y}-${m}` : '';
    }

    function actualizarPreviewPeriodosVentas() {
      const elPrev = document.getElementById('prm-preview-periodos');
      const val = _obtenerCorteVentasYM();
      if (!elPrev) return;
      if (!/^\d{4}-\d{2}$/.test(val)) {
        elPrev.textContent = 'Sin corte definido (configura el mes final Mes_12 para mostrar fechas en las tarjetas).';
        return;
      }
      const meses = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
      const [yy, mm] = val.split('-').map(Number);
      const retro = (n) => {
        const tot = (yy * 12 + (mm - 1)) - n;
        const y2 = Math.floor(tot / 12);
        const m2 = ((tot % 12) + 12) % 12;
        return `${meses[m2]} ${y2}`;
      };
      const fin = retro(0);
      elPrev.textContent = `12M: ${retro(11)} – ${fin}  |  6M: ${retro(5)} – ${fin}  |  2M: ${retro(1)} – ${fin}`;
    }

    async function guardarYEjecutarParametros() {
      const btn = document.getElementById('btn-ejecutar-modelo');
      const orig = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '⏳ Ejecutando cálculo en PostgreSQL...';
      try {
        const _num = (id, defVal) => {
          const raw = String(document.getElementById(id)?.value ?? '').replace(',', '.').trim();
          const v = parseFloat(raw);
          return Number.isFinite(v) ? v : defVal;
        };
        const payload = {
          anio_presupuesto: parseInt(document.getElementById('prm-anio').value, 10) || Number(parametrosOficiales.anio_presupuesto || 2027),
          meta_autoservicio: _num('prm-meta-auto', Number(parametrosOficiales.meta_autoservicio || 45000)),
          meta_tradicional: _num('prm-meta-trad', Number(parametrosOficiales.meta_tradicional || 37000)),
          planta_minima: _num('prm-piso', Number(parametrosOficiales.planta_minima || 2.0)),
          umbral_medio: _num('prm-umed', Number(parametrosOficiales.umbral_medio || 0.20)),
          umbral_entero: _num('prm-uent', Number(parametrosOficiales.umbral_entero || 0.60)),
          umbral_auxiliar: 0.60,
          recargo_24h: _num('prm-r24', Number(parametrosOficiales.recargo_24h || 1.0)),
          consolidar_entero_ciudad: document.getElementById('prm-consolidar').checked,
          corte_ventas_12m: _obtenerCorteVentasYM(),
        };
        const resp = await fetch('/api/parametros/ejecutar', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (resp.ok) {
          await cargarFormularioParametros();
          await cargarResumenYKPIs();
          if (typeof cargarDashboardEjecutivo === 'function') await cargarDashboardEjecutivo();
          mostrarToast(`✅ Recálculo oficial completado: PPTO=${data.planta_final_ppto} | Ventas=${data.planta_final_vtar}`);
          switchTab('ejecutivo');
        } else {
          alert('Error: ' + (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)));
        }
      } finally {
        btn.disabled = false;
        btn.innerHTML = orig;
      }
    }

    async function ejecutarSimulacion() {
      const payload = {
        meta_autoservicio: parseFloat(document.getElementById('sim-auto').value),
        meta_tradicional: parseFloat(document.getElementById('sim-trad').value),
        planta_minima: parseFloat(document.getElementById('sim-piso').value),
      };
      const res = await (await fetch('/api/simular', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      })).json();

      const box = document.getElementById('sim-result');
      box.classList.remove('hidden');
      const dPpto = res.diferencia_ppto_2026;
      const dVtar = res.diferencia_vtar_12m;
      box.innerHTML = `
        <div class="flex justify-between items-center border-b border-copgreen-600/20 pb-1.5">
          <span class="font-medium text-slate-700">Escenario PPTO Ventas:</span>
          <span class="font-extrabold text-slate-900">${res.simulado_ppto_2026.toLocaleString()} pers.
            <span class="${dPpto <= 0 ? 'text-copgreen-700' : 'text-amber-700'}">(${dPpto >= 0 ? '+' : ''}${dPpto.toFixed(1)})</span>
          </span>
        </div>
        <div class="flex justify-between items-center">
          <span class="font-medium text-slate-700">Escenario Venta Real 12M:</span>
          <span class="font-extrabold text-slate-900">${res.simulado_vtar_12m.toLocaleString()} pers.
            <span class="${dVtar <= 0 ? 'text-copgreen-700' : 'text-amber-700'}">(${dVtar >= 0 ? '+' : ''}${dVtar.toFixed(1)})</span>
          </span>
        </div>`;
    }

    async function cargarEvolucionHistorica() {
      if (!document.getElementById('lbl-ref-hist')) return;
      const data = await (await fetch('/api/historico/evolucion')).json();
      document.getElementById('lbl-ref-hist').innerText = `Comparando contra: ${data.referencia_comparativa}`;
      const contVer = document.getElementById('lista-versiones-hist');
      if (!data.versiones_guardadas.length) {
        contVer.innerHTML = `<div class="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg p-3.5"><strong>Sin cierres congelados aún.</strong> Ve a <em>Carga Base & Cierre Ciclo</em> para guardar la versión inicial P&G o trimestral.</div>`;
      } else {
        contVer.innerHTML = data.versiones_guardadas.map(v => `
          <div class="border border-slate-200 rounded-lg p-3 flex items-center justify-between bg-slate-50">
            <div>
              <div class="text-xs font-extrabold text-copgreen-800">${v.anio_ppto} · ${v.nombre_version}</div>
              <div class="text-[11px] text-slate-500">PPTO: <strong>${Number(v.planta_aprobada_ppto).toLocaleString()}</strong> | Venta: <strong>${Number(v.planta_aprobada_vtar).toLocaleString()}</strong> (${v.total_pdvs} PDVs)</div>
            </div>
            <button onclick="eliminarVersion('${v.version_id}')" class="text-xs text-red-600 hover:bg-red-50 px-2 py-1 rounded font-bold">Eliminar</button>
          </div>`).join('');
      }

      const ctxH = document.getElementById('historicoChart').getContext('2d');
      if (historicoChart) historicoChart.destroy();
      historicoChart = new Chart(ctxH, {
        type: 'bar',
        data: {
          labels: data.serie_evolucion.map(s => s.etiqueta),
          datasets: [{
            label: 'Personas',
            data: data.serie_evolucion.map(s => s.total_planta),
            backgroundColor: data.serie_evolucion.map(s => s.es_congelado ? '#198754' : '#0f766e'),
            borderRadius: 6,
            barThickness: 42
          }]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { grace: '14%' } } }, plugins: [ejDataLabelsPlugin]
      });

      document.getElementById('tabla-evolucion-zonas').innerHTML = data.comparativo_zonas.map(z => {
        const histRed = Math.round(Number(z.planta_hist || 0));
        const realRed = Math.round(Number(z.planta_real || 0));
        const actRed = Math.round(Number(z.planta_actual || 0));
        const varNeta = actRed - histRed;
        const varPct = histRed > 0 ? ((varNeta / histRed) * 100).toFixed(2) : '0.00';
        return `
        <tr class="hover:bg-slate-50">
          <td class="py-2.5 px-3 font-bold text-slate-800">${z.zona}</td>
          <td class="py-2.5 px-3 text-right">${z.num_pdv}</td>
          <td class="py-2.5 px-3 text-right font-mono">${histRed.toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono text-slate-600">${realRed.toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-copgreen-700">${actRed.toLocaleString()}</td>
          <td class="py-2.5 px-3 text-right">${badgeVariacion(varNeta)}</td>
          <td class="py-2.5 px-3 text-right font-mono font-semibold">${varNeta > 0 ? '+' : ''}${varPct}%</td>
          <td class="py-2.5 px-2.5 text-right font-mono text-slate-700">${Math.round(Number(z.admon || 0))}</td>
          <td class="py-2.5 px-2.5 text-right font-mono text-slate-700">${Math.round(Number(z.subadmon || 0))}</td>
          <td class="py-2.5 px-2.5 text-right font-mono font-bold text-slate-800">${Math.round(Number(z.asesor || 0))}</td>
          <td class="py-2.5 px-2.5 text-right font-mono text-slate-700">${Math.round(Number(z.auxiliar || 0))}</td>
        </tr>`;
      }).join('');
    }

    async function congelarHistorico() {
      const payload = {
        anio_ppto: parseInt(document.getElementById('hist-anio').value, 10),
        nombre_version: document.getElementById('hist-nombre').value.trim(),
        escenario_base: document.getElementById('hist-escenario').value,
        comentario: 'Congelado desde Suite v3.0'
      };
      if (!payload.nombre_version) return mostrarToast('Ingresa un nombre para la versión');
      const resp = await fetch('/api/historico/congelar', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      const data = await resp.json();
      if (resp.ok) {
        mostrarToast(`✅ Guardado en histórico: ${payload.nombre_version} (${data.planta_congelada.toLocaleString()} pers.)`);
      }
    }

    async function eliminarVersion(vid) {
      if (!confirm('¿Eliminar esta instantánea histórica?')) return;
      await fetch(`/api/historico/${vid}`, { method: 'DELETE' });
      cargarEvolucionHistorica();
    }

    async function cargarEstadoArchivosBase() {
      const archivos = await (await fetch('/api/archivos-base')).json();
      const obligatorios = archivos.filter(a => a.obligatorio);
      const listos = obligatorios.filter(a => a.existe);
      const faltantes = obligatorios.filter(a => !a.existe).map(a => a.filename);
      const badge = document.getElementById('badge-completitud-base');
      const txt = document.getElementById('texto-completitud-base');
      const btn = document.getElementById('btn-ejecutar-etl-base');
      if (badge && txt && btn) {
        const completo = listos.length === obligatorios.length;
        btn.disabled = !completo;
        badge.textContent = `${completo ? '✅' : '⏳'} ${listos.length} / ${obligatorios.length} obligatorios cargados`;
        badge.className = completo
          ? 'text-xs font-extrabold px-2.5 py-1 rounded-full bg-copgreen-100 text-copgreen-900 border border-copgreen-600/40'
          : 'text-xs font-extrabold px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 border border-amber-300';
        txt.textContent = completo
          ? 'Todas las fuentes obligatorias están validadas y listas. Ya puedes ejecutar el cálculo oficial.'
          : `Pendientes por subir (${faltantes.length}): ${faltantes.join(', ')}`;
      }
      document.getElementById('grid-archivos-base').innerHTML = archivos.map(a => `
        <div class="border border-slate-200 rounded-lg p-3.5 bg-white flex items-center justify-between gap-3 hover:border-copgreen-600 transition">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <span class="w-2.5 h-2.5 rounded-full ${a.existe ? 'bg-copgreen-600' : 'bg-amber-500'} shrink-0"></span>
              <span class="font-mono text-xs font-bold text-slate-800 truncate">${a.filename}</span>
            </div>
            <div class="text-[11px] text-slate-600 truncate mt-0.5">${a.titulo}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${a.grupo} · ${a.existe ? a.tamano_kb + ' KB · ' + a.ultima_modificacion : 'No cargado'}</div>
          </div>
          <div class="shrink-0 flex items-center gap-1.5">
            <a href="/api/plantillas/${a.filename}" download
               class="bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-300 text-xs font-semibold px-2.5 py-1.5 rounded-lg transition"
               title="Descargar archivo CSV guía con la estructura exacta">
              📄 Plantilla
            </a>
            <label class="bg-copgreen-50 hover:bg-copgreen-100 text-copgreen-800 border border-copgreen-600/30 text-xs font-bold px-3 py-1.5 rounded-lg cursor-pointer transition">
              Subir CSV
              <input type="file" accept=".csv" class="hidden" onchange="subirArchivoIndividual(this.files[0], '${a.filename}')" />
            </label>
          </div>
        </div>`).join('');
    }

    function manejarDropMasivo(ev) {
      ev.preventDefault();
      ev.currentTarget.classList.remove('drop-active');
      if (ev.dataTransfer.files.length) subirArchivosSeleccionados(ev.dataTransfer.files);
    }

    function renderizarResultadosCarga(data) {
      const panel = document.getElementById('panel-resultados-carga');
      if (!panel) return;
      panel.classList.remove('hidden');

      const cards = (data.resultados || []).map(r => {
        const estilos = {
          ok: 'bg-copgreen-50 border-copgreen-600/40 text-copgreen-900',
          parcial: 'bg-amber-50 border-amber-400 text-amber-950',
          rechazado: 'bg-rose-50 border-rose-400 text-rose-950',
        }[r.estado] || 'bg-slate-50 border-slate-300 text-slate-800';

        const icono = { ok: '✅', parcial: '⚠️', rechazado: '❌' }[r.estado] || 'ℹ️';
        const btnNovedades = r.reporte_novedades_url
          ? `<a href="${r.reporte_novedades_url}" download class="shrink-0 bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold px-3 py-1.5 rounded-lg shadow-xs transition">📥 Descargar Novedades CSV (${r.registros_rechazados})</a>`
          : '';

        return `
          <div class="border rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3 ${estilos}">
            <div class="min-w-0">
              <div class="text-xs font-extrabold flex items-center gap-1.5">
                <span>${icono}</span>
                <span class="font-mono">${r.archivo}</span>
                <span class="text-[10px] px-2 py-0.5 rounded-full bg-white/70 border font-bold">
                  Cargados: ${r.registros_cargados} · Rechazados: ${r.registros_rechazados}
                </span>
              </div>
              <div class="text-xs mt-1">${r.mensaje}</div>
            </div>
            ${btnNovedades}
          </div>`;
      }).join('');

      const alertaEtl = data.alerta_etl
        ? `<div class="border border-rose-400 bg-rose-50 text-rose-900 rounded-xl p-3 text-xs font-semibold">⚠️ ${data.alerta_etl}</div>`
        : '';

      panel.innerHTML = cards + alertaEtl;
    }

    async function subirArchivosSeleccionados(fileList) {
      const formData = new FormData();
      for (const f of fileList) formData.append('files', f);
      formData.append('recalcular_bd', 'false');
      mostrarToast('⏳ Validando y guardando archivos seleccionados...');
      const resp = await fetch('/api/upload-base', { method: 'POST', body: formData });
      const data = await resp.json();
      if (resp.ok) {
        renderizarResultadosCarga(data);
        await cargarEstadoArchivosBase();
        const nOk = (data.archivos_actualizados || []).length;
        mostrarToast(nOk ? `✅ ${nOk} archivo(s) validados. Cuando estén los 9 obligatorios, ejecuta el cálculo.` : '⚠️ Revisa las alertas de validación.');
      } else {
        alert('Error: ' + (data.detail || 'No se pudo procesar la carga'));
      }
    }

    async function subirArchivoIndividual(file, targetName) {
      if (!file) return;
      const formData = new FormData();
      formData.append('files', file);
      formData.append('target_filename', targetName);
      formData.append('recalcular_bd', 'false');
      mostrarToast(`⏳ Validando ${targetName}...`);
      const resp = await fetch('/api/upload-base', { method: 'POST', body: formData });
      const data = await resp.json();
      if (resp.ok) {
        renderizarResultadosCarga(data);
        await cargarEstadoArchivosBase();
        const ok = (data.archivos_actualizados || []).includes(targetName);
        mostrarToast(ok ? `✅ ${targetName} validado y guardado.` : `⚠️ ${targetName} presentó novedades.`);
      } else {
        alert('Error: ' + (data.detail || 'No se pudo procesar el archivo'));
      }
    }

    async function ejecutarCalculoBaseCargada() {
      const btn = document.getElementById('btn-ejecutar-etl-base');
      const txtOrig = btn ? btn.textContent : '';
      try {
        if (btn) {
          btn.disabled = true;
          btn.textContent = '⏳ Ejecutando ETL y Motor Presupuestal...';
        }
        mostrarToast('⏳ Cargando tablas en PostgreSQL y calculando planta...');
        const resp = await fetch('/api/ejecutar-etl-base', { method: 'POST' });
        const data = await resp.json();
        if (!resp.ok) {
          alert('No se pudo ejecutar el cálculo:\n' + (data.detail || 'Error desconocido'));
          return;
        }
        const r = data.resumen_corrida;
        mostrarToast(`✅ Cálculo exitoso (${r.pdvs_procesados} PDVs): PPTO=${r.planta_total_ppto} | Ventas=${r.planta_total_vtar}`);
        await Promise.allSettled([cargarEstadoArchivosBase(), cargarResumenYKPIs(), cargarFiltrosGeograficos()]);
      } catch (err) {
        alert('Error de conexión al ejecutar el cálculo: ' + err);
      } finally {
        if (btn) btn.textContent = txtOrig;
        await cargarEstadoArchivosBase();
      }
    }

    function exportarVistaCSV() {
      if (!currentPDVs.length) return;
      const headers = Object.keys(currentPDVs[0]);
      const rows = currentPDVs.map(r => headers.map(h => `"${String(r[h] ?? '').replace(/"/g, '""')}"`).join(','));
      const csv = '\uFEFF' + [headers.join(','), ...rows].join('\n');
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `copservir_planta_${modoExplorador}.csv`;
      a.click();
    }


    async function guardarCorteVentasRapido() {
      actualizarPreviewPeriodosVentas();
      const val = _obtenerCorteVentasYM();
      if (!/^\d{4}-\d{2}$/.test(val)) return;
      try {
        const resp = await fetch('/api/parametros/corte-ventas', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ corte_ventas_12m: val }),
        });
        if (resp.ok) {
          parametrosOficiales.corte_ventas_12m = val;
          if (typeof cargarDashboardEjecutivo === 'function') await cargarDashboardEjecutivo();
          mostrarToast(`✅ Período de ventas actualizado (${val})`);
        }
      } catch (e) {
        console.error('Error guardando corte de ventas:', e);
      }
    }
