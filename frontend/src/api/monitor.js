import request from './request'

/** 运行监控总览：并发、在线人数、日活、接口耗时；day 可查历史某天的接口排行 */
export function fetchOverview(day) {
  return request.get('/monitoring/overview', { params: day ? { day } : {} })
}
