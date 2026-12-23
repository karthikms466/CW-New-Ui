// Per-tenant Gmail/Chat service. Key = tenant id (src/tenants.js). Every service exports the same four functions.
// A tenant without an entry gets no live inbox data. Add a tenant: create src/tenants/<name>/<name>Service.js and register it here.
import * as cpm from './capital-program-manager/jordanService.js'
import * as gis from './gis/gisService.js'

export const services = {
  'tenant-001': { fetchData: cpm.fetchJordanData, refresh: cpm.refreshJordanData, signOff: cpm.signOffJordan, fetchDoc: cpm.fetchJordanDocument },
  'tenant-002': { fetchData: gis.fetchGisData, refresh: gis.refreshGisData, signOff: gis.signOffGis, fetchDoc: gis.fetchGisDocument },
}
export const serviceFor = (tenantId) => services[tenantId] || null
