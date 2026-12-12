/* Deterministic forest layout. No project writes or browser dependencies. */
(function (scope) {
  'use strict';
  function layout(nodes, collapsed = new Set()) {
    const width = 256, height = 158, gap = 32, levelGap = 72, margin = 38;
    const byId = new Map(), children = new Map(), roots = [];
    for (const node of nodes) {
      if (!node.node_id || byId.has(node.node_id)) throw Error('【研究节点】 ID 缺失或重复');
      byId.set(node.node_id, node); children.set(node.node_id, []);
    }
    for (const node of nodes) {
      if (node.parent_id == null) roots.push(node.node_id);
      else {
        if (!byId.has(node.parent_id)) throw Error('【研究节点】的上级不存在：' + node.node_id);
        children.get(node.parent_id).push(node.node_id);
      }
      for (const dep of node.depends_on || []) if (!byId.has(dep)) throw Error('依赖节点不存在：' + dep);
    }
    const visiting = new Set(), spans = new Map();
    function measure(id) {
      if (visiting.has(id)) throw Error('【研究树】的父子关系存在循环');
      if (spans.has(id)) return spans.get(id);
      visiting.add(id);
      const subs = children.get(id);
      // Check hidden branches too so collapse cannot conceal invalid structure.
      const childWidths = subs.map(measure);
      const span = collapsed.has(id) ? width : Math.max(width, childWidths.reduce((a, b) => a + b, 0) + Math.max(0, subs.length - 1) * gap);
      visiting.delete(id); spans.set(id, span); return span;
    }
    for (const node of nodes) measure(node.node_id);
    const positions = [], visible = new Set(), parentEdges = [];
    function place(id, left, depth) {
      const span = spans.get(id);
      positions.push({id, x: left + (span - width) / 2, y: margin + depth * (height + levelGap), width, height, depth});
      visible.add(id);
      if (collapsed.has(id)) return;
      const subs = children.get(id), total = subs.reduce((sum, sub) => sum + spans.get(sub), 0) + Math.max(0, subs.length - 1) * gap;
      let cursor = left + (span - total) / 2;
      for (const sub of subs) { parentEdges.push({from: id, to: sub}); place(sub, cursor, depth + 1); cursor += spans.get(sub) + gap; }
    }
    let cursor = margin;
    for (const id of roots) { place(id, cursor, 0); cursor += spans.get(id) + gap; }
    const dependencyEdges = [];
    for (const node of nodes) if (visible.has(node.node_id)) for (const dep of node.depends_on || []) {
      if (visible.has(dep)) dependencyEdges.push({from: dep, to: node.node_id});
    }
    return {nodes: positions, parentEdges, dependencyEdges, roots,
      width: Math.max(360, cursor - gap + margin),
      height: Math.max(210, ...positions.map(p => p.y + height + margin))};
  }
  scope.LTPMResearchLayout = {layout};
  if (typeof module !== 'undefined') module.exports = {layout};
})(typeof globalThis !== 'undefined' ? globalThis : this);
