(() => {
    // 同步 IIFE：一次调用批量读取多张卡片的公司在线状态。
    // 只读本地 DOM / Vue，不发任何请求，任何情况都返回 JSON 字符串。
    const TARGETS = __SIDS__;
    const MAX_SCAN = 6000;  // 全页扫描上限，避免超大页面卡住 CDP

    // 固定键顺序：card_sel / row_sel / logo / logo_cls / span_scope / row_text_len / vue
    const makeEvidence = (cardSel, rowSel, logoFound, logoCls, spanScope, rowTextLen, vue) => ({
        card_sel: cardSel || '',
        row_sel: rowSel || '',
        logo: !!logoFound,
        logo_cls: String(logoCls || '').slice(0, 40),
        span_scope: spanScope || 'none',
        row_text_len: rowTextLen || 0,
        vue: (typeof vue === 'boolean') ? vue : null,
    });

    // 从元素上的 Vue 实例取 propsData.data（与 click_vue.js 一致）
    const readVueData = (el) => {
        try {
            const vm = el && el.__vue__;
            if (!vm) return null;
            const pdRaw = vm.$options ? (vm.$options.propsData || vm.$props) : null;
            const pd = pdRaw ? (pdRaw.data || pdRaw) : null;
            return pd || null;
        } catch (e) {
            return null;
        }
    };

    // 单张卡片：判定顺序与逐卡版本完全一致（DOM 图标 > 行有文字 > Vue 布尔 > 失败）
    const probeCard = (card, cardSel, vueData) => {
        // 公司行：a.boss-info 优先，退一步 .boss-info
        let row = card.querySelector('a.boss-info');
        let rowSel = row ? 'a.boss-info' : '';
        if (!row) {
            row = card.querySelector('.boss-info');
            if (row) rowSel = '.boss-info';
        }

        // logo 在 row 内找，找不到再退到 card
        let logo = row ? row.querySelector('.boss-logo') : null;
        if (!logo) logo = card.querySelector('.boss-logo');
        const logoFound = !!logo;
        const logoCls = logo ? String(logo.className || '') : '';

        // 在线图标：先在 logo 内找，再退到整张卡片
        const spanSel = '.boss-online-icon,[class*="boss-online"]';
        let span = null;
        let spanScope = 'none';
        if (logo) {
            span = logo.querySelector(spanSel);
            if (span) spanScope = 'logo';
        }
        if (!span) {
            span = card.querySelector(spanSel);
            if (span) spanScope = 'card';
        }

        // 公司行有文字说明行已渲染；没有文字说明行还是空的（或压根没有）
        const rowTextLen = row ? String(row.innerText || row.textContent || '').trim().length : 0;
        const vueOnline = (vueData && typeof vueData.bossOnline === 'boolean') ? vueData.bossOnline : null;

        const ev = makeEvidence(cardSel, rowSel, logoFound, logoCls, spanScope, rowTextLen, vueOnline);

        // 判定顺序：DOM 图标 > 公司行有文字即离线 > Vue 布尔字段兜底
        if (span) {
            return { ok: true, online: true, source: 'dom', evidence: ev };
        }
        if (row && rowTextLen > 0) {
            return { ok: true, online: false, source: 'dom', evidence: ev };
        }
        if (typeof vueOnline === 'boolean') {
            return { ok: true, online: vueOnline, source: 'vue', evidence: ev };
        }

        // 行在但没文字 → row_empty；连行都没找到 → logo_missing。两者都交给 Python 按未知放行。
        const reason = row ? 'row_empty' : 'logo_missing';
        return { ok: false, reason: reason, evidence: ev };
    };

    try {
        const wanted = new Set(TARGETS);
        const found = {};  // sid -> {card, cardSel, vueData}

        const stillMissing = () => TARGETS.filter(t => !found[t]);
        const record = (el, cardSel, pd) => {
            if (!pd || !wanted.has(pd.securityId) || found[pd.securityId]) return;
            found[pd.securityId] = { card: el, cardSel: cardSel, vueData: pd };
        };

        // ① 优先 .job-card-box。Vue 实例可能挂在卡片本身，也可能挂在父节点
        //    （与 click_dom.js 的取法保持一致）。
        for (const el of document.querySelectorAll('.job-card-box')) {
            if (!stillMissing().length) break;
            record(el, '.job-card-box', readVueData(el) || readVueData(el.parentElement));
        }

        // ② 再找 .job-card-wrap / .job-card，并记录命中的具体类名
        if (stillMissing().length) {
            for (const el of document.querySelectorAll('.job-card-wrap,.job-card')) {
                if (!stillMissing().length) break;
                const pd = readVueData(el) || readVueData(el.parentElement);
                if (!pd) continue;
                const cls = String(el.className || '');
                record(el, cls.includes('job-card-wrap') ? '.job-card-wrap' : '.job-card', pd);
            }
        }

        // ③ 兜底：有上限的全页扫描，只补还没找到的 sid
        if (stillMissing().length) {
            const all = document.querySelectorAll('*');
            const n = Math.min(all.length, MAX_SCAN);
            for (let i = 0; i < n; i++) {
                if (!stillMissing().length) break;
                const el = all[i];
                const pd = readVueData(el);
                if (!pd || !wanted.has(pd.securityId) || found[pd.securityId]) continue;
                record(el.closest('.job-card-box,.job-card-wrap,.job-card') || el, 'full_scan', pd);
            }
        }

        // 每个请求的 sid 都要有一条探针；找不到卡片按 card_not_found 交回 Python 归 unknown
        const probes = {};
        for (const target of TARGETS) {
            const hit = found[target];
            if (!hit) {
                probes[target] = {
                    ok: false,
                    reason: 'card_not_found',
                    evidence: makeEvidence('', '', false, '', 'none', 0, null),
                };
            } else {
                probes[target] = probeCard(hit.card, hit.cardSel, hit.vueData);
            }
        }

        return JSON.stringify({ ok: true, probes: probes });
    } catch (e) {
        // 页面结构异常时返回明确失败，绝不向上抛，避免 Python 侧 json.loads 崩
        return JSON.stringify({ ok: false, reason: 'js_error', probes: {} });
    }
})()
