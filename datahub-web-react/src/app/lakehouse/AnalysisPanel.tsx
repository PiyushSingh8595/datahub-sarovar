import { Button } from '@components';
import DOMPurify from 'dompurify';
import { marked } from 'marked';
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Analysis, analyze } from './api';
import { Line, Muted, Panel, Stack } from './layout';
import { Topic, topics } from './views';

export function safeMarkdown(content:string) {
    return DOMPurify.sanitize(marked.parse(content,{async:false}),{
        ALLOWED_TAGS:['p','strong','em','ul','ol','li','pre','code','br','h3','h4','blockquote'],
        ALLOWED_ATTR:[],ALLOW_DATA_ATTR:false,ALLOW_ARIA_ATTR:false,
    });
}

export default function AnalysisPanel({urn}:{urn:string}) {
    const {t} = useTranslation('home.v2');
    const [topic,setTopic] = useState<Topic>('health');
    const [analysis,setAnalysis] = useState<Analysis>();
    const [error,setError] = useState('');
    const [loading,setLoading] = useState(false);
    const pending = useRef<AbortController>();
    useEffect(()=>()=>pending.current?.abort(),[]);
    const run = async ()=>{
        const controller = new AbortController();
        pending.current = controller;
        setLoading(true);
        setError('');
        setAnalysis(undefined);
        try {
            const result = await analyze(urn,topic,controller.signal);
            if (!controller.signal.aborted) setAnalysis(result);
        } catch (reason) {
            if (!controller.signal.aborted && reason instanceof Error) setError(reason.message);
        } finally {
            if (!controller.signal.aborted) setLoading(false);
        }
    };
    const labels = {facts:'Observed facts',causes:'Suspected causes',recommendations:'Suggested next steps'};
    return <Stack>
        <Line>
            <div><select disabled={loading} aria-label={t('lakehouse.topic','Analysis topic')} value={topic}
                onChange={event=>{setTopic(event.target.value as Topic);setAnalysis(undefined);setError('');}}>
                {Object.entries(topics).filter(([key])=>!['files','analysis'].includes(key)).map(([key,name])=><option key={key} value={key}>{name}</option>)}
            </select></div>
            <Button onClick={run} disabled={loading} isLoading={loading}>{t('lakehouse.analyze','Analyze evidence')}</Button>
        </Line>
        <Muted>{t('lakehouse.aiNote','AI-generated analysis uses authorized observations. Review the evidence before acting.')}</Muted>
        {loading && <div role="status">{t('lakehouse.analyzing','Analyzing observations…')}</div>}
        {error && <div role="alert">{error}</div>}
        {analysis && (Object.keys(labels) as (keyof Analysis)[]).map(key=><Panel key={key}>
            <h2>{labels[key]}</h2>
            <div dangerouslySetInnerHTML={{__html:safeMarkdown(analysis[key])}}/>
        </Panel>)}
    </Stack>;
}
