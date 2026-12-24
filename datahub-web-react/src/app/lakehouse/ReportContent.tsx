import { Pagination, Table, Tooltip } from '@components';
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import styled from 'styled-components';

import { Column, TableSortState } from '@components/components/Table/types';

import { EntityTabPath } from '@app/entityV2/shared/constants';
import { getEntityPath } from '@app/entityV2/shared/containers/profile/entityData';
import { useEntityRegistry } from '@app/useEntityRegistry';
import { PageRoutes } from '@conf/Global';

import { EntityType } from '@types';

import type { Report } from './api';
import { Grid, Heading, Muted, Panel, Scroll, Stack, WideGrid } from './layout';
import { charts, columns, evidenceColumns, formatMetric, hints, Metric, metricNames, Row, summaries } from './metrics';
import PolicyEditor from './PolicyEditor';
import { Filters, isTab, Page, ReadRequest, statuses, View } from './views';

const Tile = styled(Panel)`
    display:flex;
    flex-direction:column;
    gap:6px;
    height:100%;
    strong {font-size:19px; font-variant-numeric:tabular-nums;}
    a:hover & {border-color:${p=>p.theme.colors.borderBrand};}
`;
const Badge = styled.span<{$status:string}>`
    display:inline-block;
    padding: 2px 8px;
    font-size:12px;
    font-weight:700;
    border-radius:4px;
    background:${p=>p.theme.colors.bgSurface};
    color:${({$status,theme:{colors}})=>{
        if (['CRITICAL','ERROR','UNHEALTHY','TRIGGERED'].includes($status)) return colors.textError;
        if (['WARNING','MODERATE'].includes($status)) return colors.textWarning;
        if (['HEALTHY','STABLE','PASSED'].includes($status)) return colors.textSuccess;
        return $status === 'RECOVERING' ? colors.textInformation : colors.textSecondary;
    }};
`;

const Bar = styled.div<{$width:number}>`
    height:6px;
    border-radius:2px;
    margin:4px 0 12px;
    background:${p=>p.theme.colors.bgSurface};
    &::after {
        content:'';
        display:block;
        height:100%;
        width:${p=>p.$width}%;
        border-radius:inherit;
        background:${p=>p.theme.colors.buttonFillBrand};
    }
`;

const evidenceLabels = {rules:'Rule evaluation',dimensions:'Score breakdown',insights:'Active insights',transitions:'File layout verdict · 7 days',
    slowest:'Ten slowest queries',highestMemory:'Ten highest-memory queries'};
const detailTitles: Partial<Record<View,string>> = {queries:'Recent queries',policies:'Change history',maintenance:'Maintenance history'};
const links: Partial<Record<Metric,Page>> = {insights:'insights',incidents:'tables',bytes:'storage',estimatedSmallFiles:'tables'};

function target(view:Page,filters:Filters) {
    return {pathname:`${PageRoutes.LAKEHOUSE}/${view}`,search:new URLSearchParams(filters).toString()};
}

function Value({metric,row}:{metric:Metric;row:Row}) {
    const value = formatMetric(metric,row[metric]);
    if (['status','verdict','result','partitionHealth','severity','jobStatus'].includes(metric)) return <Badge $status={value}>{value}</Badge>;
    return <>{value}</>;
}

function Metrics({view,summary,filters}:{view:View;summary:Row;filters:Filters}) {
    return <Grid>{summaries[view]?.map(metric=>{
        const card = <Tile key={metric}>
            <Tooltip title={hints[metric] ?? metricNames[metric]}><Muted>{metricNames[metric]}</Muted></Tooltip>
            <strong><Value metric={metric} row={summary}/></strong>
        </Tile>;
        if (view!=='overview') return card;
        const status = metric.toUpperCase();
        const selected = statuses.includes(status) && metric !== 'incomplete' ? {...filters,status} : filters;
        return <Link key={metric} to={target(links[metric] ?? 'tables',selected)}>{card}</Link>;
    })}</Grid>;
}

function Chart({id,rows,request}:{id:keyof typeof charts;rows:Row[];request:ReadRequest}) {
    const registry = useEntityRegistry();
    const [title,metric,page] = charts[id];
    const max = Math.max(1,...rows.map(row=>typeof row[metric] === 'number' ? Number(row[metric]) : 0));
    return <Panel><h3>{title}</h3>{rows.map(row=>{
        const label = String(row.label ?? row.dataset ?? formatMetric('observed',row.observed));
        const filters = {...request.filters};
        if (id==='distribution' && statuses.includes(label)) filters.status = label;
        if (id==='domains') filters.domain=label;
        if (id==='catalogs') filters.catalog=label;
        if (id==='findings') filters.search=label;
        const value = row[metric];
        // A page has one search text, so a finding can't be combined with the one in use.
        const linked = row.urn || !(request.urn || (id==='findings' && request.filters.search));
        const link = row.urn ? getEntityPath(EntityType.Dataset,row.urn,registry,false,false,EntityTabPath.OPERATIONS,{operation:isTab(page)?page:'health'}) : target(page,filters);
        return <div key={label}>
            <Heading>{linked ? <Link to={link}>{label}</Link> : <Muted>{label}</Muted>}<strong>{formatMetric(metric,value)}</strong></Heading>
            {typeof value==='number' && <Bar $width={Math.max(0,value/max*100)}/>}
        </div>;
    })}</Panel>;
}

type SortProps = {sortState:TableSortState;onSortChange:(state:TableSortState)=>void};

function Rows({metrics,rows,view,sort}:{metrics:Metric[];rows:Row[];view:View;sort?:SortProps}) {
    const registry = useEntityRegistry();
    const {t} = useTranslation('home.v2');
    const fields: Column<Row>[] = metrics.map(metric=>({
        key:metric,title:metricNames[metric],tooltipTitle:hints[metric],sorter:!!sort,minWidth:'130px',
        render:row=>{
            if (metric==='dataset' && row.urn) return <Link to={getEntityPath(EntityType.Dataset,row.urn,registry,false,false,EntityTabPath.OPERATIONS,{operation:isTab(view)?view:'health'})}>{String(row.dataset ?? row.urn)}</Link>;
            if (metric==='finding' && row.urn && row.incidentUrn) return <Link to={getEntityPath(EntityType.Dataset,row.urn,registry,false,false,EntityTabPath.INCIDENTS)}>{String(row.finding ?? row.incidentUrn)}</Link>;
            return <Value metric={metric} row={row}/>;
        },
    }));
    if (!rows.length) return <Muted>{t('lakehouse.noResults','No observations matched the selected filters.')}</Muted>;
    return <Scroll><Table data={rows} columns={fields} size="sm" {...sort}/></Scroll>;
}

type Props = {
    view:View;
    request:ReadRequest;
    report:Report;
    sort:SortProps;
    onPage:(page:number)=>void;
    refresh:()=>void;
};

export default function ReportContent({view,request,report,sort,onPage,refresh}:Props) {
    const {t} = useTranslation('home.v2');
    const metrics = columns[view];
    const showSummary = summaries[view] && (view==='overview'||!!request.urn||view==='queries');
    return <Stack>
        <Heading>
            <Muted>{t('lakehouse.collected','Last collection · {{time}}',{time:formatMetric('collected',report.collected)})}</Muted>
            {(report.coverage || view==='partitions') && <Muted>{t('lakehouse.coverage','Observation scope · {{scope}}',{scope:report.coverage ?? 'Unknown'})}</Muted>}
        </Heading>
        {showSummary && <Metrics view={view} summary={report.summary} filters={request.filters}/>}
        {!!Object.keys(report.charts).length && <WideGrid>
            {(Object.keys(report.charts) as (keyof typeof charts)[]).map(id=>{
                const rows = report.charts[id];
                return rows?.length ? <Chart key={id} id={id} rows={rows} request={request}/> : null;
            })}
        </WideGrid>}
        {(Object.keys(evidenceColumns) as (keyof typeof evidenceColumns)[]).map(key=>{
            const rows = report.evidence[key];
            return rows && <Panel key={key}><h2>{evidenceLabels[key]}</h2>
                <Rows metrics={evidenceColumns[key]} rows={rows} view={view}/>
            </Panel>;
        })}
        {view==='policies' && <PolicyEditor policies={report.policies} refresh={refresh}/>}
        {metrics && <Panel><Stack>
            {detailTitles[view] && <h2>{detailTitles[view]}</h2>}
            <Rows metrics={metrics} rows={report.rows} view={view} sort={sort}/>
            {report.total>request.limit && <Pagination total={report.total} currentPage={request.offset/request.limit+1} itemsPerPage={request.limit} onPageChange={onPage}/>}
        </Stack></Panel>}
    </Stack>;
}
