import { Button, Icon, Loader } from '@components';
import { ArrowClockwise } from '@phosphor-icons/react/dist/csr/ArrowClockwise';
import { CloudSlash } from '@phosphor-icons/react/dist/csr/CloudSlash';
import React, { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation } from 'react-router-dom';

import { SortingState, TableSortState } from '@components/components/Table/types';

import Reference from './Reference';
import ReportContent from './ReportContent';
import { Grid, Heading, Line, Muted, Notice, Panel, Stack } from './layout';
import { useReport } from './useReport';
import { filters, Filters, ReadRequest, statuses, View } from './views';

const unsorted = {sortColumn:null,sortOrder:SortingState.ORIGINAL};
const limit = 20;

function initialFilters(search:string):Filters {
    const params = new URLSearchParams(search);
    return Object.fromEntries(Object.keys(filters).filter(key=>params.has(key)).map(key=>[key,params.get(key)]));
}

function FilterForm({initial,dataset,apply}:{initial:Filters;dataset:boolean;apply:(filters:Filters)=>void}) {
    const {t} = useTranslation('home.v2');
    const [values,setValues] = useState(initial);
    const invalid = (!!values.from && !!values.to && values.from>values.to) ||
        (!!values.minScore && !!values.maxScore && Number(values.minScore)>Number(values.maxScore));
    return <Panel as="form" onSubmit={event=>{
        event.preventDefault();
        if (!invalid) apply(Object.fromEntries(Object.entries(values).filter(([,value])=>value)));
    }}><Stack>
        <Grid>
            {(Object.keys(filters) as (keyof Filters)[]).filter(key=>!dataset || ['search','from','to','status'].includes(key)).map(key=>{
                const props = {value:values[key] ?? '',onChange:(event:React.ChangeEvent<HTMLInputElement|HTMLSelectElement>)=>setValues({...values,[key]:event.target.value})};
                const type = key==='from'||key==='to' ? 'date' : key.endsWith('Score') ? 'number' : 'text';
                return <label key={key}>{filters[key]}
                    {key==='status'? <select {...props}><option value="">{t('lakehouse.all','All')}</option>
                        {statuses.map(status=><option key={status}>{status}</option>)}</select>:
                        <input type={type} {...props} maxLength={256} min={type==='number'?0:undefined} max={type==='number'?100:undefined}/>}
                </label>;
            })}
        </Grid>
        <Line>
            <Button type="submit" disabled={invalid}>{t('lakehouse.apply','Apply filters')}</Button>
            <Button type="button" variant="text" onClick={()=>{setValues({});apply({});}}>{t('lakehouse.reset','Clear')}</Button>
            {invalid && <Muted role="alert">{t('lakehouse.range','Check the order of the date and score limits.')}</Muted>}
        </Line>
    </Stack></Panel>;
}

const descriptions: Record<View,string> = {
    overview:'Health, storage and maintenance across monitored Iceberg tables',
    tables:'File layout, unified health and the latest observation for each dataset',
    health:'Backend evaluations, active insights and seven-day health history',
    files:'File sizes, small files and partition distribution',
    partitions:'Results cover only the partitions evaluated by the collector.',
    storage:'Orphan counts are heuristic estimates. Physical cleanup is unavailable.',
    snapshots:'Commit activity, snapshot retention and workload thresholds',
    manifests:'Manifest growth, metadata size and entry density',
    users:'Resource usage by user and client application',
    queries:'Trino query volume, latency and resource use',
    maintenance:'Compaction configuration and job history. Maintenance requests and execution are unavailable.',
    policies:'Effective thresholds, operational rules and configuration history',
    insights:'Detected conditions, supporting evidence and remediation',
};

export default function Workspace({view,urn}:{view:View;urn?:string}) {
    const {t} = useTranslation('home.v2');
    const {search} = useLocation();
    const [selected,setSelected] = useState<Filters>(()=>urn ? {} : initialFilters(search));
    const [open,setOpen] = useState(false);
    const [page,setPage] = useState(1);
    const [scope,setScope] = useState<ReadRequest['scope']>('latest');
    const [sort,setSort] = useState<TableSortState>(unsorted);
    const request = useMemo<ReadRequest>(()=>({
        urn,filters:selected,offset:(page-1)*limit,limit,
        ...(sort.sortColumn && sort.sortOrder!==SortingState.ORIGINAL ? {sort:sort.sortColumn,descending:sort.sortOrder===SortingState.DESCENDING}:{}),
        ...(view==='partitions'?{scope}:{}),
    }),[urn,selected,page,sort,view,scope]);
    const {report,error,refresh,loading} = useReport(view,request);
    const count = Object.keys(selected).length;
    return <Stack>
        <Heading>
            <Muted>{descriptions[view]}</Muted>
            <Line>
                {view==='partitions' && <div><select aria-label={t('lakehouse.scope','Partition scope')} value={scope}
                    onChange={event=>{setPage(1);setScope(event.target.value==='lastTen'?'lastTen':'latest');}}>
                    <option value="latest">{t('lakehouse.latest','Latest partition')}</option>
                    <option value="lastTen">{t('lakehouse.ten','Last ten partitions')}</option>
                </select></div>}
                {view!=='policies' && <Button variant="outline" aria-expanded={open} onClick={()=>setOpen(!open)}>
                    {t('lakehouse.filters','Filters')}{count ? ` (${count})` : ''}
                </Button>}
                <Button variant="outline" disabled={loading} onClick={refresh} icon={{icon:ArrowClockwise}}>{t('lakehouse.refresh','Refresh')}</Button>
            </Line>
        </Heading>
        {open && <FilterForm initial={selected} dataset={!!urn} apply={values=>{setSelected(values);setPage(1);setOpen(false);}}/>}
        {urn && (view==='queries'||view==='users') && <Muted>{t('lakehouse.resources','Resource totals cover entire queries involving this dataset. A query can access multiple datasets.')}</Muted>}
        {loading && <Line role="status"><Loader/>{t('lakehouse.loading','Loading observations…')}</Line>}
        {error && <Notice role="alert"><Line><Icon icon={CloudSlash} size="lg"/><strong>{error}</strong></Line>
            <Button variant="text" onClick={refresh}>{t('lakehouse.retry','Retry')}</Button></Notice>}
        {report && <ReportContent view={view} request={request} report={report} onPage={setPage} refresh={refresh}
            sort={{sortState:sort,onSortChange:state=>{setPage(1);setSort(state);}}}/>}
        {['policies','health','files','insights'].includes(view) && <Reference view={view}/>}
    </Stack>;
}
