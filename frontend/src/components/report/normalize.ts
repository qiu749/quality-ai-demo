import { TOOL_LABELS } from '../../api/client'

export function stripLeakedToolMarkup(text: string): string {
  let out = String(text || '')
  if (!out.includes('<')) return out
  out = out
    .replace(/<tool_calls(?::[\w-]+)?>[\s\S]*?<\/tool_calls(?::[\w-]+)?>/gi, '')
    .replace(/<tool_call(?::[\w-]+)?>[\s\S]*?<\/tool_call(?::[\w-]+)?>/gi, '')
    .replace(/<function_calls?>[\s\S]*?<\/function_calls?>/gi, '')
    .replace(/<invoke\b[^>]*>[\s\S]*?<\/invoke>/gi, '')
    .replace(/<think(?:ing)?>[\s\S]*?<\/think(?:ing)?>/gi, '')
    .replace(/<(?:tool_calls?|function_calls?|think(?:ing)?)(?::[\w-]+)?>[\s\S]*$/i, '')
    .replace(/<\/?(?:tool_calls?|arg_key|arg_value|function_calls?|invoke|think(?:ing)?)(?::[\w-]+)?>/gi, '')
    .replace(/\n{3,}/g, '\n\n')
  return out.trim()
}

const TYPE_LABEL: Record<string, string> = {
  outlier: '测量值离群',
  near_spec_limit: '接近规格限值',
  near_spec_limit_share: '接近规格限值的样本占比偏高',
  yield_decline: '合格率下降',
  yield_drop: '良率下降风险',
  yield_below_target: '检验合格率低于目标',
  fail_records: '不合格检验记录',
  measurement_drop: '测量值下降趋势',
  distribution_shift: '分布下移',
  volatility_increase: '波动增大',
  low_cpk: '过程能力偏低',
  machine_name_difference: '设备测量值差异',
  part_model_difference: '产品测量值差异',
  insufficient_evidence: '证据不足',
  no_threshold_signal: '未达阈值信号',
  defect_concentration: '不良类型集中',
  equipment: '设备质量异常',
  material_lot: '物料批次异常',
  recurrence: '历史异常复发',
  process_margin: '过程裕量综合信号',
  spec_unavailable: '规格限字段缺失',
  cpk_unavailable: '过程能力暂无法估算',
  equipment_unavailable: '设备字段缺失',
  product_unavailable: '产品字段缺失',
  rule_hit: '质量规则信号',
}

const VERIFY_TOOL_LABEL: Record<string, string> = {
  get_yield_summary: '核查当前窗口总体检验合格率与样本量',
  get_yield_trend: '查看合格率时间趋势变化',
  detect_trend_anomaly: '核实趋势是否存在连续下降或阶段偏移',
  group_quality_metrics: '按设备、产品与批次分组定位异常范围',
  compare_quality_metrics: '与同类对象或上一时间窗口进行对比',
  get_defect_distribution: '查看不良类型分布以确认主要不良项',
  get_batch_trace: '对异常批次进行过站与配粉对齐复核',
  analyze_measurement_process: '复核测量值过程波动、离群与规格裕量',
  search_quality_knowledge: '对照场景 SOP 与历史案例排查',
}

export function unwrapResult(input: any): { result: any; report: any } {
  if (!input) return { result: null, report: null }
  let cur = input
  for (let i = 0; i < 3; i++) {
    if (cur?.report && (cur.report.summary || cur.report.metrics || cur.report.risks || cur.report.findings)) {
      return { result: cur, report: cur.report }
    }
    if (cur?.summary || cur?.metrics || cur?.header) {
      return { result: input.result ? input : { report: cur, ...cur }, report: cur }
    }
    if (cur?.report) cur = cur.report
    else break
  }
  return { result: input, report: input.report || input }
}

export function pct(value: number | null | undefined, digits = 2) {
  if (value == null || Number.isNaN(Number(value))) return ''
  return `${(Number(value) * 100).toFixed(digits)}%`
}

export function ruleLabel(type?: string) {
  if (!type) return ''
  return TYPE_LABEL[type] || type
}

export function toShanghai(ts?: string) {
  if (!ts) return ''
  const s = String(ts).trim()
  if (!s) return ''
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(s) && !/[zZ]|[+-]\d{2}:\d{2}$/.test(s)) {
    return s.replace('T', ' ').slice(0, 16)
  }
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return s
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d)
  const get = (type: string) => parts.find((x) => x.type === type)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
}

function inferObject(title: string, risk: any) {
  const t = String(title || '').trim()
  const raw = [risk?.object, risk?.check_item, risk?.label, risk?.machine, risk?.equipment, risk?.product]
  const distinctVal = raw.map((x) => String(x || '').trim()).find((s) => s && s !== t)
  if (distinctVal) {
    if (distinctVal === 'measurement_unavailable') return '测量值字段不可用'
    return distinctVal
  }
  const m = t.match(/^([A-Za-z][A-Za-z0-9._\-]*)/)
  if (m && t.length > m[1].length) return m[1]
  return '当前分析窗口'
}

function isYieldRisk(risk: any) {
  const blob = `${risk?.risk_type || ''} ${risk?.title || ''} ${risk?.rule_label || ''}`
  return /yield|合格率/.test(blob)
}

function looksLikeEvidence(text?: string, title?: string) {
  const s = String(text || '').trim()
  if (!s || s === String(title || '').trim()) return false
  return /\d/.test(s)
}


function evidencePoints(risk: any, report: any): { label: string; value: string }[] {
  if (Array.isArray(risk?.evidence_points) && risk.evidence_points.length) {
    return risk.evidence_points.filter((p: any) => p?.label && p?.value && String(p.value) !== String(risk.title || ''))
  }
  const metrics = report?.metrics || {}
  const points: { label: string; value: string }[] = []
  const add = (label: string, value: any) => {
    if (value == null || value === '' || String(value) === String(risk?.title || '')) return
    points.push({ label, value: String(value) })
  }
  if (isYieldRisk(risk)) {
    const rate = risk?.current ?? metrics.inspection_pass_rate
    const target = risk?.baseline ?? metrics.target_yield
    add('当前检验合格率', pct(rate) || null)
    add('质量目标', pct(target) || null)
    if (rate != null && target != null) add('目标差异', `${((Number(rate) - Number(target)) * 100).toFixed(2)} 个百分点`)
    add('样本数量', risk?.sample_size ?? metrics.inspected_qty)
    if (risk?.fail_qty != null || metrics.fail_qty != null) add('不合格数量', risk?.fail_qty ?? metrics.fail_qty)
  }
  add('均值', risk?.mean)
  add('规格下限', risk?.lsl)
  add('规格上限', risk?.usl)
  add('距下限裕量', risk?.margin)
  if (risk?.share != null) add('靠近规格下限占比', pct(risk.share))
  add('离群数量', risk?.count)
  if (risk?.min != null && risk?.max != null) add('离群极值', `${risk.min} ~ ${risk.max}`)
  add('估算 Cpk', risk?.cpk)
  add('前期均值', risk?.early_mean)
  add('后期均值', risk?.late_mean)
  add('实际查询范围', risk?.window_label || risk?.window_label)
  const text = String(risk?.evidence || risk?.phenomenon || '').trim()
  if (!points.length && looksLikeEvidence(text, risk?.title)) {
    add('数据证据', text)
  }
  return points
}

function evidenceText(points: { label: string; value: string }[]) {
  return points.map((p) => `${p.label} ${p.value}`).join('；')
}

export function severityRank(level?: string) {
  const s = String(level || '').toLowerCase()
  if (s === 'high' || s === '高') return 0
  if (s === 'medium' || s === '中') return 1
  if (s === 'low' || s === '低') return 2
  return 3
}

export function severityLabel(level?: string) {
  const s = String(level || '').toLowerCase()
  if (s === 'high' || s === '高') return '高'
  if (s === 'low' || s === '低') return '低'
  if (s === 'medium' || s === '中') return '中'
  return level || '—'
}

export function chartHasData(spec: any) {
  if (!spec || spec.type === 'defect_pareto_empty') return false
  if (spec.points?.some((p: any) => p?.yield_rate != null || p?.value != null)) return true
  if (spec.defects?.some((d: any) => (d?.qty || 0) > 0)) return true
  if (spec.bins?.some((b: any) => (b?.qty || 0) > 0)) return true
  if (spec.groups?.some((g: any) => g?.mean != null || g?.yield_rate != null || g?.qty)) return true
  if (spec.boxes?.length || spec.boxplots?.length) return true
  return ['mean', 'p10', 'p90', 'lsl', 'usl'].some((k) => spec[k] != null)
}

export function toolLabel(name: string) {
  return (TOOL_LABELS as any)[name] || name
}

export function normalizeReport(input: any, steps?: any[]) {
  const { result, report } = unwrapResult(input)
  if (!report) return null
  const metrics = report.metrics || {}
  const coverage = report.coverage || report.details?.coverage || result?.coverage || {}
  const conclusion = report.summary || report.conclusion || {}
  const rawRisks = (report.risks?.length ? report.risks : report.details?.findings_all || report.findings || [])
  const allRisks = rawRisks.map((r: any) => {
    const title = r.title || r.phenomenon || '风险事项'
    const object = inferObject(title, r)
    const points = evidencePoints({ ...r, title, object }, report)
    const ev = looksLikeEvidence(r.evidence, title)
      ? String(r.evidence).trim()
      : (evidenceText(points) || [r.evidence, r.phenomenon].map((x) => String(x || '').trim()).find((s) => s && s !== title) || '')
    const rawCheck = String(r.check_item || '').trim()
    const cleanCheck = rawCheck && rawCheck !== title ? (TYPE_LABEL[rawCheck] ? '' : rawCheck) : ''
    const cleanSignals = Array.isArray(r.signals)
      ? r.signals.map((s: any) => ({
          ...s,
          rule_label: ruleLabel(s.rule_label) || ruleLabel(s.risk_type) || ruleLabel(s.type),
          check_item: TYPE_LABEL[String(s.check_item || '')] ? '' : s.check_item,
        }))
      : r.signals
    const cleanToVerify = Array.isArray(r.to_verify)
      ? r.to_verify.map((v: any) => {
          const s = String(v || '').trim()
          return VERIFY_TOOL_LABEL[s] || TYPE_LABEL[s] || s
        })
      : r.to_verify
    return {
      ...r,
      title,
      object,
      check_item: cleanCheck,
      rule_label: ruleLabel(r.rule_label) || ruleLabel(r.risk_type),
      signals: cleanSignals,
      to_verify: cleanToVerify,
      evidence_points: points.length ? points : (ev ? [{ label: '数据证据', value: ev }] : []),
      evidence: ev,
    }
  })
  allRisks.sort((a: any, b: any) => severityRank(a.level) - severityRank(b.level))
  const rawHeaderName = String(report.header?.name || '').trim()
  const fallbackTaskName = String(result?.task || '').trim()
  const safeTaskTitle = fallbackTaskName && fallbackTaskName.length <= 36 ? fallbackTaskName : ''
  const nameIsRisk = !!rawHeaderName && allRisks.some((r: any) => r.title === rawHeaderName)
  const resolvedName = (!nameIsRisk && rawHeaderName && rawHeaderName.length <= 48)
    ? rawHeaderName
    : (safeTaskTitle || '质量分析报告')
  const timeRange = (report.header && report.header.time_range_label) || coverage?.window_label || [coverage?.details?.window_start_shanghai || coverage?.window_start_shanghai || result?.start_time_shanghai, coverage?.details?.window_end_shanghai || coverage?.window_end_shanghai || result?.end_time_shanghai].filter(Boolean).join(' — ')
  const header = {
    name: resolvedName,
    scene: (report.header && report.header.scene) || ({ led: 'LED 封装', smt: 'SMT 演示' } as any)[String(result?.scenario || '')] || result?.scenario || '',
    time_range_label: timeRange,
    data_source: (report.header && report.header.data_source) || result?.source_label || '',
    completeness: (report.header && report.header.completeness) || coverage?.label || '',
    completeness_class: (report.header && report.header.completeness_class) || coverage?.class || '',
    completed_at: toShanghai((report.header && report.header.completed_at) || result?.created_at || result?.completed_at || ''),
  }
  const items = (metrics.items || []).filter((m: any) => m?.value != null && m.value !== '')
  let metricItems = items.length
    ? items
    : [
        { key: 'inspected_qty', label: '检验数量', value: metrics.inspected_qty, kind: 'number' },
        { key: 'inspection_pass_rate', label: '检验合格率', value: metrics.inspection_pass_rate, kind: 'rate' },
        { key: 'fail_qty', label: '不合格数量', value: metrics.fail_qty, kind: 'number' },
        { key: 'high_risk_count', label: '高风险数量', value: metrics.high_risk_count, kind: 'number' },
        { key: 'watch_risk_count', label: '待关注风险数量', value: metrics.watch_risk_count ?? allRisks.filter((r: any) => r.kind === '已发生异常' || r.kind === '潜在风险').length, kind: 'number' },
        { key: 'vs_target', label: '相对目标', value: metrics.vs_target, kind: 'pp' },
      ].filter((m) => m.value != null && m.value !== '')
  if (!items.length && Number(metrics.inspected_qty || 0) === 0) {
    metricItems = metricItems.filter((m: any) => m.key === 'inspected_qty')
  }

  const executive = (Array.isArray(conclusion.executive) && conclusion.executive.length
    ? conclusion.executive
    : [conclusion.quality_status, [conclusion.occurred_anomalies, conclusion.potential_risks, conclusion.top_issue ? `建议优先关注：${conclusion.top_issue}。` : ''].filter(Boolean).join(' ')]
  ).map((p: any) => stripLeakedToolMarkup(String(p || ''))).filter(Boolean).slice(0, 2)
  const bodyMarkdown = stripLeakedToolMarkup(String(report.body_markdown || ''))
  const sections = (Array.isArray(report.sections) ? report.sections : []).map((s: any) => ({
    ...s,
    heading: stripLeakedToolMarkup(String(s?.heading || '')),
    markdown: stripLeakedToolMarkup(String(s?.markdown || '')),
  })).filter((s: any) => s.markdown)

  const charts = (report.charts || []).filter(chartHasData)
  const toolRuns = report.tool_runs || report.investigation || report.evidence || steps || result?.tool_calls || []
  const rawGroups = report.recommendation_groups || { priority: [], investigate_objects: [], methods: report.recommendations || [], missing_data: [] }
  const cleanRecList = (arr: any) => (Array.isArray(arr) ? arr.map((x: any) => stripLeakedToolMarkup(String(x || ''))).filter(Boolean) : [])
  const groups = {
    priority: cleanRecList(rawGroups.priority),
    investigate_objects: cleanRecList(rawGroups.investigate_objects),
    methods: cleanRecList(rawGroups.methods),
    missing_data: cleanRecList(rawGroups.missing_data),
  }
  const uniq = (arr: any[]) => {
    const seen = new Set<string>()
    const out: string[] = []
    for (const item of arr || []) {
      const s = String(item || '').trim()
      if (!s || seen.has(s)) continue
      seen.add(s)
      out.push(s)
    }
    return out
  }
  const operatorLimits = uniq(report.limitations || [])
  const technicalLimits = uniq(report.details?.limitations || []).filter((line) => !operatorLimits.includes(line))

  const isFocusedMetrics = items.length > 0 && !items.some((m: any) => m.key === 'inspection_pass_rate')
  return {
    result,
    report,
    header,
    executive,
    bodyMarkdown,
    sections,
    metrics,
    metricItems,
    yieldNote: isFocusedMetrics ? '' : (metrics.yield_note || '检验合格率由拉力、推力等抽检结果计算，不等于产线生产良率。'),
    indicators: metrics.measurement_indicators || [],
    charts,
    risks: allRisks,
    recommendations: cleanRecList(report.recommendations),
    recommendationGroups: groups,
    limitations: operatorLimits,
    technicalLimits,
    coverage,
    modelNote: report.model_note || report.details?.model_note || result?.model_note || '',
    toolRuns,
    disclaimer: report.details?.disclaimer || '',
    ruleDisclaimer: report.details?.rule_disclaimer || '',
  }
}
