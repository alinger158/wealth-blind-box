import request from './request'

/** 运行监控总览：并发、在线人数、日活、接口耗时；day 可查历史某天的接口排行 */
export function fetchOverview(day) {
  return request.get('/monitoring/overview', { params: day ? { day } : {} })
}

/** 导出监控 CSV（kind: daily=每天汇总，endpoints=某天接口明细；返回 Blob） */
export function exportMonitor(kind, day) {
  return request.get('/monitoring/export', {
    params: { kind, ...(day ? { day } : {}) },
    responseType: 'blob',
  })
}
