import { useCallback, useEffect, useRef, useState } from 'react';

import { useUserContext } from '@app/context/useUserContext';

import { getReport, Report } from './api';
import type { ReadRequest, View } from './views';

type Response = {key:string; report?:Report; error?:string};

export function useReport(view: View, request: ReadRequest) {
    const {urn: actor} = useUserContext();
    const [revision,setRevision] = useState(0);
    const [response,setResponse] = useState<Response>();
    // Keep only recent successful reads in this mounted workspace. Never persist telemetry in browser storage.
    const cache = useRef(new Map<string,{report:Report;expires:number}>());
    const key = JSON.stringify([actor,view,request,revision]);
    const refresh = useCallback(() => {
        cache.current.clear();
        setRevision(value => value+1);
    },[]);
    useEffect(()=>{
        const controller = new AbortController();
        const cached = cache.current.get(key);
        if (cached && cached.expires > Date.now()) {
            setResponse({key,report:cached.report});
        } else {
            getReport(view,request,controller.signal).then(report=>{
                if (controller.signal.aborted) return;
                if (cache.current.size >= 10) cache.current.clear();
                cache.current.set(key,{report,expires:Date.now()+30000});
                setResponse({key,report});
            }).catch((error: Error)=>{
                if (!controller.signal.aborted) setResponse({key,error:error.message});
            });
        }
        return ()=>controller.abort();
    },[key,request,view]);
    return {refresh,loading:response?.key !== key,report:response?.key===key ? response.report : undefined,error:response?.key===key ? response.error : undefined};
}
