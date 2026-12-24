import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router-dom';
import styled from 'styled-components';

import { useDataNotCombinedWithSiblings, useEntityData } from '@app/entityV2/shared/EntityContext';
import { EntityTabPath } from '@app/entityV2/shared/constants';
import { getEntityPath } from '@app/entityV2/shared/containers/profile/entityData';
import { ErrorBoundary } from '@app/sharedV2/ErrorHandling/ErrorBoundary';
import { useEntityRegistry } from '@app/useEntityRegistry';
import { PageRoutes } from '@conf/Global';

import type { GetDatasetQuery } from '@graphql/dataset.generated';
import { useGetLineageCountsQuery } from '@graphql/lineage.generated';
import { EntityType } from '@types';

import AnalysisPanel from './AnalysisPanel';
import Workspace from './Workspace';
import { icebergIdentity } from './identity';
import { Heading, Line, Muted, Stack, Surface } from './layout';
import { isTab, tabs } from './views';

const Navigation = styled.nav`
    display:flex;
    gap:18px;
    overflow-x:auto;
    border-bottom:1px solid ${p=>p.theme.colors.border};
    a {white-space:nowrap; padding:10px 0;color:${p=>p.theme.colors.textSecondary};}
    a[aria-current] {color:${p=>p.theme.colors.textBrand};border-bottom:2px solid currentColor;font-weight:700;}
`;
const Body = styled(Stack)`padding: 16px 20px 32px;`;

export default function DatasetOperations() {
    const {t} = useTranslation('home.v2');
    const registry = useEntityRegistry();
    const {urn,entityData} = useEntityData();
    const dataset = useDataNotCombinedWithSiblings<GetDatasetQuery | undefined>()?.dataset;
    const canonical = icebergIdentity(dataset);
    const location = useLocation();
    const params = new URLSearchParams(location.search);
    const chosen = params.get('operation') ?? 'health';
    const tab = isTab(chosen) ? chosen : 'health';
    const {data} = useGetLineageCountsQuery({variables:{urn},skip:!canonical});
    if (!canonical || !dataset || dataset.urn !== urn) return <Muted>{t('lakehouse.mapping','No unique Iceberg mapping is available.')}</Muted>;
    const lineage = data?.entity;
    const unknown = t('lakehouse.unavailable','Unavailable');
    const owners = entityData?.ownership?.owners?.map(({owner})=>registry.getDisplayName(owner.type,owner)).join(', ');
    const context = [
        dataset.env,owners || unknown,entityData?.domain?.domain?.properties?.name || unknown,
    ].join(' · ');
    const path = (name:EntityTabPath)=>getEntityPath(EntityType.Dataset,urn,registry,false,false,name);
    return <Surface><Body>
        <Heading>
            <h2>{dataset.properties?.qualifiedName || dataset.name}</h2>
            <Link to={PageRoutes.LAKEHOUSE}>{t('navLinks.lakehouse','Lakehouse Operations')}</Link>
        </Heading>
        <Muted>{context}<br/>{urn}{urn !== canonical && <><br/>{canonical}</>}</Muted>
        <Line>
            <Link to={path(EntityTabPath.LINEAGE)}>{t('lakehouse.lineage','{{up}} upstream · {{down}} downstream',{
                up:lineage && 'upstream' in lineage ? lineage.upstream?.total ?? unknown : unknown,
                down:lineage && 'downstream' in lineage ? lineage.downstream?.total ?? unknown : unknown,
            })}</Link>
            <Link to={path(EntityTabPath.QUALITY)}>{t('lakehouse.quality','Quality and assertions')}</Link>
            <Link to={path(EntityTabPath.INCIDENTS)}>{t('lakehouse.incidents','Open incidents ({{total}})',{total:dataset.activeIncidents?.total ?? unknown})}</Link>
        </Line>
        <Navigation aria-label={t('lakehouse.dataset','Dataset operations')}>
            {Object.entries(tabs).map(([key,label])=>{
                const next = new URLSearchParams(location.search);
                next.set('operation',key);
                return <Link key={key} aria-current={tab===key?'page':undefined} to={{...location,search:next.toString()}}>{label}</Link>;
            })}
        </Navigation>
        <ErrorBoundary resetKeys={[urn,tab]}>
            {tab==='analysis' ? <AnalysisPanel key={canonical} urn={canonical}/> : <Workspace key={canonical+tab} view={tab} urn={canonical}/>}
        </ErrorBoundary>
    </Body></Surface>;
}
