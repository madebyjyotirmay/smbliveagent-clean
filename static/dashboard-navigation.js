// Shared navigation for Live tool events, committed analysis, and sidebar links.
(function (root) {
  function focus(document, request) {
    let target;
    if (request.section === 'steps') {
      const trace = document.getElementById('agent-trace');
      const bulletin = document.getElementById('analysis-bulletin');
      if (!trace || !bulletin) return false;
      trace.open = true; bulletin.open = true;
      target = trace;
    } else if (request.section === 'planning_trace') {
      target = document.getElementById('agent-trace');
      if (!target) return false;
      target.open = true;
    } else if (request.section === 'summary' || request.section === 'campaigns') {
      target = document.getElementById(request.section === 'summary' ? 'metrics' : 'campaigns');
    } else if (Number.isInteger(request.campaign_id) && request.campaign_id > 0) {
      target = document.querySelector(`[data-id="${request.campaign_id}"]`)?.closest('article');
    }
    if (!target) return false;
    target.scrollIntoView({block:'start'});
    const focusTarget = ['steps','planning_trace'].includes(request.section) ? target.querySelector('summary') : target;
    if (!focusTarget.hasAttribute('tabindex') && request.campaign_id) focusTarget.setAttribute('tabindex','-1');
    focusTarget.focus({preventScroll:true});
    return true;
  }
  function completed(event) {
    return !event?.replayed && ['analysis.completed','planning.completed'].includes(event?.type);
  }
  root.DashboardNavigation = {focus, completed};
  if (typeof module !== 'undefined') module.exports = root.DashboardNavigation;
})(globalThis);
