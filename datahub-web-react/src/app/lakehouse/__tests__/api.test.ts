import { afterEach, describe, expect, it, vi } from 'vitest';

import { analyze, getReport, parseReport, savePolicy } from '../api';
import { ICEBERG_PLATFORM, icebergIdentity } from '../identity';
import { formatMetric } from '../metrics';

const urn = `urn:li:dataset:(${ICEBERG_PLATFORM},catalog.db.events,PROD)`;
const iceberg = {urn,env:'PROD',platform:{urn:ICEBERG_PLATFORM}};
const request = {urn,filters:{},offset:0,limit:20};
const report = {urn,summary:{files:0,averageBytes:null,verdict:'EMPTY',score:0},rows:[],total:0};
afterEach(()=>vi.unstubAllGlobals());

describe('canonical table identity',()=>{
    it('uses a unique explicit Iceberg sibling in the same environment',()=>{
        const trino = {urn:'urn:li:dataset:(urn:li:dataPlatform:trino,catalog.db.events,PROD)',env:'PROD',platform:{urn:'urn:li:dataPlatform:trino'}};
        const siblingsSearch = {total:1,searchResults:[{entity:iceberg}]};
        expect(icebergIdentity(iceberg)).toBe(urn);
        expect(icebergIdentity(trino)).toBeUndefined();
        expect(icebergIdentity({...trino,siblingsSearch})).toBe(urn);
        expect(icebergIdentity({...trino,env:'DEV',siblingsSearch})).toBeUndefined();
        expect(icebergIdentity({...trino,siblingsSearch:{...siblingsSearch,total:2}})).toBeUndefined();
        expect(icebergIdentity({...trino,siblingsSearch:{total:2,searchResults:[{entity:iceberg},{entity:iceberg}]}})).toBeUndefined();
    });
});

describe('operations boundary',()=>{
    it('preserves backend verdicts, unknown measurements, actual zeroes and suppression',()=>{
        const data=parseReport({...report,evidence:{rules:[{rule:'U1',suppressed:true,result:'TRIGGERED'}]}},request);
        expect(data.summary.verdict).toBe('EMPTY');
        expect(data.evidence.rules?.[0].suppressed).toBe(true);
        expect(formatMetric('files',data.summary.files)).toBe('0');
        expect(formatMetric('averageBytes',data.summary.averageBytes)).toBe('Unavailable');
        expect(formatMetric('p50Ms',0)).toBe('0 ms');
        expect(formatMetric('bytes',1048576)).toBe('1 MiB');
    });
    it('rejects mismatched scopes, malformed measurements and unbounded responses',()=>{
        expect(()=>parseReport({...report,urn:undefined},request)).toThrow();
        expect(()=>parseReport({...report,summary:{score:{}}},request)).toThrow();
        expect(()=>parseReport({...report,rows:Array(21).fill({}),total:21},request)).toThrow();
        expect(()=>parseReport({...report,evidence:{insights:[{urn:urn.replace('PROD','DEV')}]}},request)).toThrow();
    });
    it('uses the same-origin gateway and never sends arbitrary analysis evidence',async()=>{
        const fetcher=vi.fn().mockResolvedValue(Response.json({urn,facts:'facts',causes:'causes',recommendations:'next'}));
        vi.stubGlobal('fetch',fetcher);
        await analyze(urn,'health',new AbortController().signal);
        expect(fetcher).toHaveBeenCalledWith('/api/lakehouse/analysis',expect.objectContaining({
            credentials:'same-origin',redirect:'error',body:JSON.stringify({urn,topic:'health'}),
        }));
    });
    it('sanitizes access errors and surfaces stale policy versions',async()=>{
        vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(new Response('private',{status:403})).mockResolvedValueOnce(new Response('',{status:409})));
        const {signal}=new AbortController();
        await expect(getReport('users',request,signal)).rejects.toThrow(/permission/);
        await expect(savePolicy({kind:'rule',active:true,id:'test',version:'1',values:{}},signal)).rejects.toThrow(/changed/);
    });
});
