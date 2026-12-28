/**
 * Domain adapters: the extension seam for design areas.
 *
 * Projection I/O, validation, rendering, style statistics, research policy,
 * and the scaffold machinery are domain-neutral.  Domain-specific guidance,
 * templates, and required brief fields belong here and in that domain's
 * template/skill documents.  Only `building` is implemented in this release;
 * the other entries deliberately carry `supported: false` so the tools never
 * pretend that a building template is valid for a tunnel or bridge.
 */
export const DOMAIN_ADAPTERS = Object.freeze({
  building: {
    id: 'building',
    label: '建筑物（building）',
    supported: true,
    projectTemplate: 'project',
    requiredBriefFields: [
      'use / occupants', 'required rooms and functions', 'forbidden outcomes',
      'size or envelope limits', 'style / materials', 'reference files',
      'web-research permission', 'delivery formats',
    ],
    guidanceDoc: 'docs/GUIDE.md',
    notes: '完整支持：参考/提示词设计、层高与屋顶等建筑指南、项目脚手架、校验与预览。',
  },
  tunnel: {
    id: 'tunnel',
    label: '隧道（tunnel，预留）',
    supported: false,
    projectTemplate: null,
    requiredBriefFields: ['clearance gauge', 'portal style', 'ventilation / lighting', 'alignment and length'],
    guidanceDoc: null,
    notes: '当前版本只支持建筑物。不可直接复用住宅层高/屋顶规则；需定义净空、线形、衬砌/支护、通风与照明等领域规则。',
  },
  bridge: {
    id: 'bridge',
    label: '桥梁（bridge，预留）',
    supported: false,
    projectTemplate: null,
    requiredBriefFields: ['span and supports', 'deck/structural form', 'clearance', 'railings and access'],
    guidanceDoc: null,
    notes: '当前版本只支持建筑物。需定义桥型、跨径、支座/桥台、桥面与栏杆、通航/净空等领域规则。',
  },
  large_structure: {
    id: 'large_structure',
    label: '大型结构（large_structure，预留）',
    supported: false,
    projectTemplate: null,
    requiredBriefFields: ['site and scale', 'structural hierarchy', 'circulation and staging', 'performance and build limits'],
    guidanceDoc: null,
    notes: '当前版本只支持建筑物。大型结构与单栋住宅的尺度、分区、结构层级和校验策略不同，需要单独的领域适配器与验证 profile。',
  },
})

export function getDomainAdapter(domainId) {
  return DOMAIN_ADAPTERS[domainId]
}

export function supportedDomainIds() {
  return Object.values(DOMAIN_ADAPTERS).filter((d) => d.supported).map((d) => d.id)
}

export function domainIds() {
  return Object.keys(DOMAIN_ADAPTERS)
}
