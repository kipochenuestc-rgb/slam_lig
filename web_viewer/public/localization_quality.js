const labels = {loading:'启动中',ready:'待播放',waiting_scan:'等待扫描',searching:'未定位 · 搜索中',
    confirming:'未定位 · 验证候选',relocalizing:'定位丢失 · 重新搜索',
    waiting_fusion:'等待融合位姿',tracking:'定位正常',degraded:'定位质量下降',lost:'定位丢失',
    failed:'任务失败',done:'回放完成',stopped:'已停止'};
const reasons = {fitness_limit:'拟合误差超限',low_inlier_fraction:'内点比例不足',
    waiting_current_prior:'等待当前扫描时刻的 GNSS 先验，未使用旧起点搜索',
    awaiting_confirmation:'候选尚未通过连续扫描确认',
    fusion_uncertainty:'融合水平不确定度超过 2 m',no_recent_accepted_pose:'超过 2 秒没有有效配准约束',
    translation_x_limit:'X 修正超限',translation_y_limit:'Y 修正超限',translation_z_limit:'Z 修正超限',
    translation_limit:'平移修正超限',rotation_limit:'旋转修正超限',not_converged:'配准未收敛',
    iteration_limit:'达到迭代上限',invalid_result:'结果包含无效数值',
    insufficient_scan_points:'扫描有效点不足',insufficient_map_points:'搜索范围内地图点不足'};
const number = (value, digits=2) => Number.isFinite(value) ? value.toFixed(digits) : '—';
export function displayHealth(data) {
    const health = data.health || {state:data.state};
    const q = health.quality;
    const covariance = health.covariance;
    const gnss=health.gnss;
    const validCovariance = covariance?.valid;
    const stale = covariance?.trusted===false ? '（未用于有效定位）' : covariance?.stale ? '（已过期）' : '';
    const badge = document.getElementById('health-state');
    badge.textContent = (health.paused ? '已暂停 · ' : '') + (labels[health.state] || '等待定位');
    badge.dataset.state = health.state;
    const matching = q ?
        '内点 ' + number(q.inlier_fraction*100,1) + '%　误差 ' + number(q.fitness_m2,3) + ' m²' : '暂无配准质量数据';
    document.getElementById('quality-summary').textContent = matching + (validCovariance ?
        '　水平 σ ' + number(covariance.horizontal_sigma_major_m,3) + ' m' + stale : '　协方差暂无数据');
    const values = [
        ['最新配准',q ? (q.accepted ? '通过' : '拒绝') : '—'],
        ['配准模式',q?.relaxed ? '降级：GNSS 与融合检查通过，短时放宽匹配门槛' : '严格'],
        ['GNSS 权重状态',gnss ? ({fixed:'固定解',recovering:'固定解恢复确认中',uncertain:'非固定解，已降权'}[gnss.quality_state] || (gnss.fixed?'固定解':'非固定解')) : '—'],
        ['GNSS 固定解连续样本',gnss?.confirmation_count ?? '—'],
        ['GNSS 水平测量方差',gnss?.horizontal_variance_m2!=null ? number(gnss.horizontal_variance_m2,3)+' m²' : '—'],
        ['初始化连续确认',q?.confirmation_required ? (q.confirmation_count ?? 0)+' / '+q.confirmation_required : '—'],
        ['内点比例 / 门限',q ? number(q.inlier_fraction*100,1)+'% / > '+number((q.inlier_limit ?? .75)*100,1)+'%' : '—'],
        ['拟合误差 / 门限',q ? number(q.fitness_m2,3)+' / < '+number(q.fitness_limit_m2 ?? .3,3)+' m²' : '—'],
        ['有效配准 / 总扫描',health.scans == null ? '—' : health.accepted+' / '+health.scans],
        ['连续拒绝',health.consecutive_rejected ?? '—'],
        ['融合位姿延迟',number(health.pose_age_s)+' s'],
        ['NDT 处理延迟',number(health.ndt_age_s)+' s'],
        ['距最近有效配准',number(health.accepted_pose_age_s)+' s'],
        ['计算耗时',q ? number(q.compute_s*1000,0)+' ms' : '—'],
        ['平移 / 旋转修正',q ? number(q.correction_m)+' m / '+number(q.correction_rad*180/Math.PI,1)+'°' : '—'],
        ['X / Y / Z 修正量',q?.correction_xyz_m ? q.correction_xyz_m.map(v=>number(v,3)).join(' / ')+' m' : '—'],
        ['X / Y / Z 修正门限',q?.translation_limits_xyz_m ? q.translation_limits_xyz_m.map(v=>number(v)).join(' / ')+' m' : '—'],
        ['迭代次数',q?.iterations ?? '—'],
        ['扫描 / 局部地图点数',q ? (q.source_points ?? '—')+' / '+(q.target_points ?? '—') : '—'],
        ['搜索范围',q?.search_position_radius_m!=null ? q.search_position_radius_m+' m' : health.initialization ? health.initialization.radius_m+' m' : '—'],
        ['NDT 候选 / 粗搜索候选',q ? (q.search_candidates ?? 0)+' / '+(q.search_seeds ?? 0) : '—']
    ];
    values.push(
        ['水平最大主轴标准差（1σ）',validCovariance ? number(covariance.horizontal_sigma_major_m,3)+' m'+stale : '—'],
        ['位置方差 E / N / U',validCovariance ? covariance.position_variance_m2.map(v=>number(v,4)).join(' / ')+' m²' : '—'],
        ['位置标准差 E / N / U（1σ）',validCovariance ? covariance.position_sigma_m.map(v=>number(v,3)).join(' / ')+' m' : '—'],
        ['姿态方差 roll / pitch / yaw',validCovariance ? covariance.orientation_variance_rad2.map(v=>number(v,6)).join(' / ')+' rad²' : '—'],
        ['姿态标准差 roll / pitch / yaw（1σ）',validCovariance ? covariance.orientation_sigma_deg.map(v=>number(v,3)).join(' / ')+'°' : '—'],
        ['协方差状态',validCovariance ? (covariance.trusted===false ? '诊断值，当前无有效定位' : covariance.stale ? '已过期' : '有效') : covariance?.reason || '等待 EKF 输出']
    );
    const matrix = document.getElementById('covariance-matrix');
    matrix.replaceChildren();
    if (validCovariance) {
        const heading = document.createElement('tr');
        for (const name of ['',...covariance.axes]) {
            const cell = document.createElement('th');cell.textContent = name;heading.append(cell);
        }
        matrix.append(heading);
        covariance.matrix.forEach((row,i) => {
            const line = document.createElement('tr'), label = document.createElement('th');
            label.textContent = covariance.axes[i];line.append(label);
            for (const value of row) {
                const cell = document.createElement('td');cell.textContent = value.toExponential(3);line.append(cell);
            }
            matrix.append(line);
        });
    }
    const container = document.getElementById('quality-values');
    container.replaceChildren(...values.map(([label,value]) => {
        const item = document.createElement('div'), title = document.createElement('dt'), detail = document.createElement('dd');
        title.textContent = label; detail.textContent = value; item.append(title,detail); return item;
    }));
    document.getElementById('quality-reasons').textContent = (health.rejection_reasons || []).map(reason=>reasons[reason] || reason).join(' · ');
    document.getElementById('quality-context').textContent = data.folder || '';
}
