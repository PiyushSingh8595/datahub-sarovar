import { Button } from '@components';
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Policy, savePolicy } from './api';
import { Grid, Heading, Line, Muted, Panel, Stack } from './layout';
import { formatMetric } from './metrics';

function PolicyForm({policy,refresh}:{policy:Policy;refresh:()=>void}) {
    const {t} = useTranslation('home.v2');
    const [editing,setEditing] = useState(false);
    const [saving,setSaving] = useState(false);
    const [error,setError] = useState('');
    const pending = useRef<AbortController>();
    useEffect(()=>()=>pending.current?.abort(),[]);

    const submit = async (event:React.FormEvent<HTMLFormElement>)=>{
        event.preventDefault();
        if (!editing || !policy.editable || pending.current) return;
        const form = new FormData(event.currentTarget);
        const values = Object.fromEntries(policy.parameters.map(({key})=>[key,Number(form.get('value.'+key))]));
        const controller = new AbortController();
        pending.current=controller;
        setSaving(true);
        setError('');
        try {
            await savePolicy({kind:policy.kind,id:policy.id,version:policy.version,active:form.has('active'),values},controller.signal);
            if (!controller.signal.aborted) refresh();
        } catch (reason) {
            if (!controller.signal.aborted && reason instanceof Error) setError(reason.message);
        } finally {
            pending.current=undefined;
            if (!controller.signal.aborted) setSaving(false);
        }
    };
    return <Panel><form onSubmit={submit}><Stack>
        <Heading>
            <h3>{policy.id}</h3>
            <Muted>{policy.kind} · {policy.version}</Muted>
        </Heading>
        {policy.description && <div>{policy.description}</div>}
        <Grid>{policy.parameters.map(param=><label key={param.key}>
            {param.label} {param.unit}
            {editing ? <input name={`value.${param.key}`} type="number" required disabled={saving} step={param.step ?? 'any'}
                min={param.minimum} max={param.maximum} defaultValue={param.value}/> : <strong>{param.value}</strong>}
        </label>)}</Grid>
        <Line>
            {editing ? <label><Line><input name="active" type="checkbox" defaultChecked={policy.active} disabled={saving}/>{t('lakehouse.active','Active')}</Line></label>
                : <strong>{policy.active ? t('lakehouse.active','Active') : t('lakehouse.inactive','Inactive')}</strong>}
            <Muted>{formatMetric('updated',policy.updated)} · {formatMetric('updatedBy',policy.updatedBy)}</Muted>
        </Line>
        {error && <div role="alert">{error}</div>}
        {policy.editable && <Line>{editing ? <>
            <Button type="submit" disabled={saving} isLoading={saving}>{t('lakehouse.save','Save changes')}</Button>
            <Button type="button" variant="outline" disabled={saving} onClick={()=>{setEditing(false);setError('');}}>{t('lakehouse.cancel','Cancel')}</Button>
        </> : <Button type="button" variant="outline" onClick={()=>setEditing(true)}>{t('lakehouse.edit','Edit')}</Button>}</Line>}
    </Stack></form></Panel>;
}

export default function PolicyEditor({policies,refresh}:{policies:Policy[];refresh:()=>void}) {
    const {t}=useTranslation('home.v2');
    if (!policies.length) return <Muted>{t('lakehouse.noSettings','No effective policies were returned.')}</Muted>;
    return <Stack>{policies.map(policy=><PolicyForm key={`${policy.kind}:${policy.id}:${policy.version}`} policy={policy} refresh={refresh}/>)}</Stack>;
}
