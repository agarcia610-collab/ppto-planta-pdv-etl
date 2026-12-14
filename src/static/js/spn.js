// ===================================================================
    // MÓDULO SUPERNUMERARIOS (SPN) Y GOBIERNO DE CLUSTERS
    // ===================================================================
    let currentSpnClusters = [];
    let currentGobiernoSpn = [];
    let paginaActualSpnC = 1;
    let paginaActualGspn = 1;

    function cambiarPaginaSpnC(p) {
      paginaActualSpnC = p;
      renderizarTablaSpnClusters();
    }

    function cambiarPaginaGspn(p) {
      paginaActualGspn = p;
      renderizarTablaGobiernoSpn();
    }

    async function cargarVistaSPN() {
      const zona = document.getElementById('spn-filtro-zona').value;
      const buscar = document.getElementById('spn-buscar').value;
      const params = new URLSearchParams();
      if (zona) params.append('zona', zona);
      if (buscar) params.append('buscar', buscar);

      const d = await (await fetch(`/api/spn/resumen?${params.toString()}`)).json();
              const nov = d.novedades_medicas || { fija: 0, spn: 0, total: 0 };
        const elEjNov = document.getElementById('ej-badge-novedades');
        if (elEjNov) elEjNov.textContent = `Novedades médicas: ${nov.total} (Fija: ${nov.fija} · SPN: ${nov.spn})`;
        const elMatVal = document.getElementById('matriz-val-novedades');
        const elMatSub = document.getElementById('matriz-sub-novedades');
        if (elMatVal) elMatVal.textContent = Number(nov.total).toLocaleString('es-CO');
        if (elMatSub) elMatSub.textContent = `Fija: ${nov.fija} · SPN: ${nov.spn}`;

        const k = d.kpis;
      document.getElementById('spn-factor-lbl').innerText = `${k.criterios.factor_spn} (${k.criterios.dias_habiles_spn_anio} / ${k.criterios.dias_no_laborados_anio} días)`;
      document.getElementById('spn-estado-bolsa').innerText = k.clusters_congelados > 0
        ? `🔒 Bolsa Anual Conservada Activa (${k.clusters_congelados} clusters)`
        : 'Modo Dinámico (recalcula según planta activa)';

      document.getElementById('spn-kpis').innerHTML = `
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-copgreen-600">
          <div class="text-[11px] font-bold text-copgreen-700 uppercase">Total SPN (PPTO Venta)</div>
          <div class="text-2xl font-extrabold text-copgreen-700 mt-1">${k.total_spn_sug_ppto}</div>
          <div class="text-[11px] font-semibold text-slate-700 mt-1">Planta Fija: ${Number(k.planta_fija_sug_ppto || 0).toLocaleString()}</div>
          <div class="text-[11px] text-slate-500">Ad/Sub:${k.spn_admon_sug_ppto} · As:${k.spn_asesor_sug_ppto} · Aux:${k.spn_auxiliar_sug_ppto}</div>
        </div>
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-amber-600">
          <div class="text-[11px] font-bold text-amber-800 uppercase">Total SPN (Planta Fija Sugerida)</div>
          <div class="text-2xl font-extrabold text-amber-900 mt-1">${k.total_spn_ppto}</div>
          <div class="text-[11px] font-semibold text-slate-700 mt-1">Planta Fija: ${Number(k.planta_fija_ppto || 0).toLocaleString()}</div>
          <div class="text-[11px] text-slate-500">Ad/Sub:${k.spn_admon_ppto} · As:${k.spn_asesor_ppto} · Aux:${k.spn_auxiliar_ppto}</div>
        </div>
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-teal-600">
          <div class="text-[11px] font-bold text-teal-700 uppercase">Total SPN (Venta 12M)</div>
          <div class="text-2xl font-extrabold text-teal-800 mt-1">${k.total_spn_vtar}</div>
          <div class="text-[11px] font-semibold text-slate-700 mt-1">Planta Fija: ${Number(k.planta_fija_vtar || 0).toLocaleString()}</div>
          <div class="text-[11px] text-slate-500">Ad/Sub:${k.spn_admon_vtar} · As:${k.spn_asesor_vtar} · Aux:${k.spn_auxiliar_vtar}</div>
        </div>
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-slate-500">
          <div class="text-[11px] font-bold text-slate-500 uppercase">Clusters SPN</div>
          <div class="text-2xl font-extrabold text-slate-800 mt-1">${k.total_clusters}</div>
          <div class="text-[11px] text-slate-500 mt-1">PDVs Activos: ${k.pdvs_activos}</div>
        </div>
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-rose-500">
          <div class="text-[11px] font-bold text-rose-700 uppercase">PDVs Cerrados (Año)</div>
          <div class="text-2xl font-extrabold text-rose-700 mt-1">${k.pdvs_cerrados}</div>
          <div class="text-[11px] text-slate-500 mt-1">Redistribuidos si bolsa congelada</div>
        </div>
        <div class="bg-white p-4 rounded-xl shadow-sm border border-t-4 border-t-amber-500">
          <div class="text-[11px] font-bold text-amber-700 uppercase">Excluidos de Gasto</div>
          <div class="text-2xl font-extrabold text-amber-800 mt-1">${k.pdvs_excluidos_dist}</div>
          <div class="text-[11px] text-slate-500 mt-1">Suman al cálculo, $0 en dist.</div>
        </div>`;

      currentSpnClusters = d.clusters;
      paginaActualSpnC = 1;
      document.getElementById('spn-contador-clusters').innerText = `${d.clusters.length} Clusters`;
      renderizarTablaSpnClusters();
      cargarHistoricoSPN();
    }

    function renderizarTablaSpnClusters() {
      const start = (paginaActualSpnC - 1) * ITEMS_POR_PAGINA;
      const slice = currentSpnClusters.slice(start, start + ITEMS_POR_PAGINA);
      document.getElementById('tabla-spn-clusters').innerHTML = slice.map(c => `
        <tr class="hover:bg-slate-50">
          <td class="py-2.5 px-3 text-[11px] font-bold text-slate-700">${c.zona}</td>
          <td class="py-2.5 px-3 font-semibold text-slate-800">${c.municipios_comparten_spn} ${c.bolsa_congelada ? '<span class="text-[10px] bg-amber-100 text-amber-900 px-1.5 py-0.5 rounded ml-1">🔒</span>' : ''}</td>
          <td class="py-2.5 px-3 text-right font-mono text-slate-600">${c.pdvs_activos}</td>
          <td class="py-2.5 px-3 text-right font-mono font-bold text-slate-800">${c.pdvs_participantes}</td>
          <td class="py-2.5 px-3 text-right font-mono">${c.ppto_planta}</td>
          <td class="py-2.5 px-3 text-right font-mono bg-copgreen-50/40 text-slate-700">${c.spn_admon_ppto}</td>
          <td class="py-2.5 px-3 text-right font-mono bg-copgreen-50/40 font-bold text-copgreen-800">${c.spn_asesor_ppto}</td>
          <td class="py-2.5 px-3 text-right font-mono bg-copgreen-50/40 text-amber-800">${c.spn_auxiliar_ppto}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-copgreen-700 bg-copgreen-50/40">${c.total_spn_ppto}</td>
          <td class="py-2.5 px-3 text-right font-mono font-extrabold text-teal-700 bg-teal-50/40">${c.total_spn_vtar}</td>
          <td class="py-2.5 px-3 text-right font-mono font-bold text-slate-700">${Number(c.dist_total_ppto).toFixed(2)}</td>
        </tr>`).join('');
      renderizarControlesPaginacion('paginacion-spn-clusters', paginaActualSpnC, currentSpnClusters.length, 'cambiarPaginaSpnC');
    }

    async function toggleBolsaSPN(activar) {
      const resp = await fetch(`/api/spn/bolsa-congelada?activar=${activar}`, { method: 'POST' });
      const d = await resp.json();
      mostrarToast(activar ? `🔒 Bolsa Anual SPN congelada (${d.total_spn_ppto} SPN)` : '🔓 Bolsa liberada a modo dinámico');
      cargarVistaSPN();
    }

    async function cargarHistoricoSPN() {
      const items = await (await fetch('/api/spn/historico')).json();
      const el = document.getElementById('lista-historico-spn');
      if (!items.length) {
        el.innerHTML = '<div class="text-xs text-slate-400 col-span-3">Aún no hay cierres históricos de SPN guardados.</div>';
        return;
      }
      el.innerHTML = items.map(h => `
        <div class="border border-slate-200 rounded-lg p-3 bg-slate-50 text-xs">
          <div class="font-extrabold text-copgreen-800">${h.anio_ppto} · ${h.nombre_version}</div>
          <div class="text-slate-600 mt-1">SPN PPTO: <strong>${h.total_spn_ppto}</strong> | SPN Venta: <strong>${h.total_spn_vtar}</strong></div>
          <div class="text-[10px] text-slate-400 mt-1">Factor: ${h.factor_spn} · Activos: ${h.pdvs_activos} · Excluidos: ${h.pdvs_excluidos_dist}</div>
        </div>`).join('');
    }

    async function guardarHistoricoSPN() {
      const payload = {
        anio_ppto: parseInt(document.getElementById('spn-hist-anio').value, 10),
        nombre_version: document.getElementById('spn-hist-nombre').value.trim(),
        comentario: document.getElementById('spn-hist-obs').value.trim(),
      };
      if (!payload.nombre_version) return mostrarToast('Ingresa un nombre para el cierre SPN');
      const resp = await fetch('/api/spn/historico/congelar', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
      });
      if (resp.ok) {
        mostrarToast('✅ Histórico de SPN guardado en PostgreSQL.');
        cargarHistoricoSPN();
      }
    }

    let gspnClustersDisponibles = [];
    let gspnClustersSeleccionados = new Set();
    let gspnCiudadesPorZona = {};
    let gspnPdvModal = null;
    let gspnMunicipiosMarcados = new Set();

    function toggleDropdownClustersGSPN() {
      document.getElementById('gspn-clusters-dropdown').classList.toggle('hidden');
    }

    document.addEventListener('click', (ev) => {
      const wrap = document.getElementById('gspn-cluster-dropdown-wrap');
      const dd = document.getElementById('gspn-clusters-dropdown');
      if (wrap && dd && !wrap.contains(ev.target)) dd.classList.add('hidden');
    });

    function actualizarLabelClustersGSPN() {
      const lbl = document.getElementById('gspn-clusters-btn-lbl');
      const n = gspnClustersSeleccionados.size;
      if (n === 0) lbl.innerText = 'Todos los Clusters SPN';
      else if (n === 1) lbl.innerText = Array.from(gspnClustersSeleccionados)[0];
      else lbl.innerText = `${n} Clusters seleccionados`;
    }

    function renderizarOpcionesClustersGSPN() {
      const q = (document.getElementById('gspn-cluster-search').value || '').toLowerCase().trim();
      const lista = document.getElementById('gspn-clusters-list');
      const filtrados = gspnClustersDisponibles.filter(c => c.toLowerCase().includes(q));
      if (!filtrados.length) {
        lista.innerHTML = '<div class="p-2 text-slate-400">Sin clusters coincidentes</div>';
        return;
      }
      lista.innerHTML = filtrados.map(c => {
        const checked = gspnClustersSeleccionados.has(c) ? 'checked' : '';
        const safe = c.replace(/'/g, "\\'");
        return `
          <label class="flex items-center gap-2 py-1.5 px-1.5 hover:bg-copgreen-50 rounded cursor-pointer">
            <input type="checkbox" ${checked} onchange="toggleClusterFiltroGSPN('${safe}', this.checked)" class="w-3.5 h-3.5 accent-copgreen-600 shrink-0" />
            <span class="text-slate-700 leading-tight">${c}</span>
          </label>`;
      }).join('');
    }

    function toggleClusterFiltroGSPN(cluster, isChecked) {
      if (isChecked) gspnClustersSeleccionados.add(cluster);
      else gspnClustersSeleccionados.delete(cluster);
      actualizarLabelClustersGSPN();
      cargarGobiernoSPN();
    }

    function limpiarClustersSeleccionadosGSPN() {
      gspnClustersSeleccionados.clear();
      actualizarLabelClustersGSPN();
      renderizarOpcionesClustersGSPN();
      cargarGobiernoSPN();
    }

    function alCambiarZonaGSPN() {
      gspnClustersSeleccionados.clear();
      actualizarLabelClustersGSPN();
      cargarGobiernoSPN();
    }

    async function cargarGobiernoSPN() {
      const zona = document.getElementById('gspn-filtro-zona').value;
      const estado = document.getElementById('gspn-filtro-estado').value;
      const buscar = document.getElementById('gspn-buscar').value;
      const params = new URLSearchParams();
      if (zona) params.append('zona', zona);
      gspnClustersSeleccionados.forEach(c => params.append('clusters', c));
      if (estado) params.append('estado', estado);
      if (buscar) params.append('buscar', buscar);

      const d = await (await fetch(`/api/spn/reglas-pdv?${params.toString()}`)).json();
      gspnClustersDisponibles = d.clusters_disponibles || [];
      gspnCiudadesPorZona = d.ciudades_por_zona || {};
      renderizarOpcionesClustersGSPN();

      currentGobiernoSpn = d.items;
      paginaActualGspn = 1;
      document.getElementById('gspn-contador').innerText = `${d.total} PDVs`;
      renderizarTablaGobiernoSpn();
    }

    function renderizarTablaGobiernoSpn() {
      const start = (paginaActualGspn - 1) * ITEMS_POR_PAGINA;
      const slice = currentGobiernoSpn.slice(start, start + ITEMS_POR_PAGINA);
      document.getElementById('tabla-gobierno-spn').innerHTML = slice.map((r, idx) => `
        <tr class="${!r.activo_operacion ? 'bg-rose-50/40' : (!r.participa_distribucion ? 'bg-amber-50/40' : 'hover:bg-slate-50')}">
          <td class="py-2 px-3 font-mono font-bold text-slate-700">${r.cod_contable}</td>
          <td class="py-2 px-3">
            <div class="font-bold text-slate-800">${r.punto_de_venta}</div>
            <div class="text-[10px] text-slate-500">${r.ciudad} · ${r.zona}</div>
          </td>
          <td class="py-2 px-3">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-semibold text-slate-800 bg-slate-100 border border-slate-200 px-2.5 py-1 rounded-lg">${r.municipios_comparten_spn}</span>
              <button type="button" onclick="abrirModalClusterSPN(${start + idx})"
                      class="shrink-0 bg-copgreen-50 hover:bg-copgreen-100 text-copgreen-800 border border-copgreen-600/30 px-2 py-1 rounded-lg text-[11px] font-bold transition">
                🧩 Reasignar
              </button>
            </div>
          </td>
          <td class="py-2 px-3 text-center">
            <input id="gspn-act-${r.cod_contable}" type="checkbox" ${r.activo_operacion ? 'checked' : ''} class="w-4 h-4 accent-copgreen-600 cursor-pointer" />
          </td>
          <td class="py-2 px-3 text-center">
            <input id="gspn-part-${r.cod_contable}" type="checkbox" ${r.participa_distribucion ? 'checked' : ''} class="w-4 h-4 accent-copgreen-600 cursor-pointer" />
          </td>
          <td class="py-2 px-3 text-right font-mono font-bold text-copgreen-700">${Number(r.dist_total_ppto).toFixed(2)}</td>
          <td class="py-2 px-3 text-center">
            <button type="button" onclick="guardarReglaSPN('${r.cod_contable}', '${r.municipios_comparten_spn.replace(/'/g, "\\'")}')"
                    class="bg-copgreen-600 hover:bg-copgreen-700 text-white px-2.5 py-1 rounded text-[11px] font-bold">
              💾 Guardar
            </button>
          </td>
        </tr>`).join('');
      renderizarControlesPaginacion('paginacion-gobierno-spn', paginaActualGspn, currentGobiernoSpn.length, 'cambiarPaginaGspn');
    }

    function abrirModalClusterSPN(idx) {
      const r = currentGobiernoSpn[idx];
      if (!r) return;
      gspnPdvModal = r;
      gspnMunicipiosMarcados = new Set(
        String(r.municipios_comparten_spn || r.ciudad).split('-').map(s => s.trim()).filter(Boolean)
      );
      document.getElementById('mcspn-titulo').innerText = `Cluster SPN · ${r.punto_de_venta} (${r.cod_contable})`;
      document.getElementById('mcspn-subtitulo').innerText = `Municipio base: ${r.ciudad} · ${r.zona}`;
      document.getElementById('mcspn-buscar-mun').value = '';
      renderizarCheckboxesMunicipiosModal();
      const modal = document.getElementById('modal-cluster-spn');
      modal.classList.remove('hidden');
      modal.classList.add('flex');
    }

    function cerrarModalClusterSPN() {
      const modal = document.getElementById('modal-cluster-spn');
      modal.classList.add('hidden');
      modal.classList.remove('flex');
      gspnPdvModal = null;
    }

    function renderizarCheckboxesMunicipiosModal() {
      if (!gspnPdvModal) return;
      const q = (document.getElementById('mcspn-buscar-mun').value || '').toLowerCase().trim();
      const baseZona = gspnCiudadesPorZona[gspnPdvModal.zona] || [];
      const todos = Array.from(new Set([...baseZona, ...Array.from(gspnMunicipiosMarcados)])).sort((a, b) => a.localeCompare(b));
      const filtrados = todos.filter(m => m.toLowerCase().includes(q));

      document.getElementById('mcspn-lista-municipios').innerHTML = filtrados.map(m => {
        const chk = gspnMunicipiosMarcados.has(m) ? 'checked' : '';
        const safe = m.replace(/'/g, "\\'");
        const esPropio = m === gspnPdvModal.ciudad ? ' <span class="text-[10px] text-copgreen-700 font-bold">(Propio)</span>' : '';
        return `
          <label class="flex items-center gap-2 p-2 rounded-lg bg-white border border-slate-200 hover:border-copgreen-600 cursor-pointer text-xs">
            <input type="checkbox" ${chk} onchange="toggleMunicipioModal('${safe}', this.checked)" class="w-4 h-4 accent-copgreen-600 shrink-0" />
            <span class="truncate font-medium text-slate-800">${m}${esPropio}</span>
          </label>`;
      }).join('');

      const canonico = Array.from(gspnMunicipiosMarcados).sort((a, b) => a.localeCompare(b)).join(' - ');
      document.getElementById('mcspn-preview').innerText = canonico || '⚠️ Selecciona al menos un municipio';
    }

    function toggleMunicipioModal(mun, isChecked) {
      if (isChecked) gspnMunicipiosMarcados.add(mun);
      else gspnMunicipiosMarcados.delete(mun);
      renderizarCheckboxesMunicipiosModal();
    }

    function dejarSoloEnSuMunicipio() {
      if (!gspnPdvModal) return;
      gspnMunicipiosMarcados = new Set([gspnPdvModal.ciudad]);
      renderizarCheckboxesMunicipiosModal();
    }

    async function confirmarModalClusterSPN() {
      if (!gspnPdvModal) return;
      const canonico = Array.from(gspnMunicipiosMarcados).sort((a, b) => a.localeCompare(b)).join(' - ');
      if (!canonico) return alert('Debes marcar al menos un municipio.');
      const cod = gspnPdvModal.cod_contable;
      cerrarModalClusterSPN();
      await guardarReglaSPN(cod, canonico);
    }

    async function guardarReglaSPN(cod, clusterCanonico) {
      const payload = {
        cod_contable: cod,
        municipios_comparten_spn: clusterCanonico,
        activo_operacion: document.getElementById(`gspn-act-${cod}`).checked,
        participa_distribucion: document.getElementById(`gspn-part-${cod}`).checked,
        observacion: 'Actualizado desde Gestión Clusters SPN (Selector Canónico)',
      };
      const resp = await fetch('/api/spn/reglas-pdv', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
      });
      if (resp.ok) {
        mostrarToast(`✅ PDV ${cod} actualizado -> ${clusterCanonico}`);
        cargarGobiernoSPN();
      } else {
        alert('No se pudo guardar: ' + (await resp.text()));
      }
    }

    // Inicialización rápida (sin recalcular el motor al abrir)
    cargarFormularioParametros();
    cargarFiltrosGeograficos();
    cargarResumenYKPIs();
    switchTab('detalle-global');
