(() => {
    const jobs = [];
    const seen = new Set();
    const MAX_JOBS = 300;

    // 读一个 Vue 实例上的岗位数据。没有数据的实例也记 uid，保持原实现
    // 「每个实例只看一次」的语义。
    const collect = (vm) => {
        if (!vm || seen.has(vm._uid)) return;
        seen.add(vm._uid);

        const propsData = vm.$options?.propsData || vm.$props || {};
        const innerData = propsData.data;

        if (innerData && innerData.securityId && innerData.jobName) {
            jobs.push({
                securityId: innerData.securityId,
                jobName: innerData.jobName,
                salaryDesc: innerData.salaryDesc || '',
                areaDistrict: innerData.areaDistrict || '',
                brandName: innerData.brandName || '',
            });
        }
    };

    // 定向路径：岗位数据挂在卡片本身或它的直接父节点上（与 click_dom.js
    // 的取法一致）。选择器沿用 click_vue.js 的同一组卡片类名。
    const cards = document.querySelectorAll(
        '.job-card-box,.job-card-wrap,.job-card,[class*="job-card"]'
    );
    for (const card of cards) {
        // 父节点在前，保持与全量扫描相同的文档顺序
        collect(card.parentElement && card.parentElement.__vue__);
        if (jobs.length >= MAX_JOBS) break;
        collect(card.__vue__);
        if (jobs.length >= MAX_JOBS) break;
    }

    // 回退路径：一条都没捞到说明页面结构换了，退回全量扫描，保证不哑火。
    if (jobs.length === 0) {
        for (const el of document.querySelectorAll('*')) {
            collect(el.__vue__);
            if (jobs.length >= MAX_JOBS) break;
        }
    }

    return JSON.stringify(jobs);
})()
