import { Button, Icon, Loader, Pagination, Table } from '@components';
import { Database } from '@phosphor-icons/react/dist/csr/Database';
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import styled from 'styled-components';

import { EntityTabPath } from '@app/entityV2/shared/constants';
import { getEntityPath } from '@app/entityV2/shared/containers/profile/entityData';
import { useEntityRegistry } from '@app/useEntityRegistry';

import { useGetSearchResultsForMultipleCardsQuery } from '@graphql/search.generated';
import { EntityType } from '@types';

import { ICEBERG_PLATFORM } from './identity';
import { Heading, Line, Muted, Panel, Stack } from './layout';

const Empty = styled(Stack)`
    text-align:center;
    align-items:center;
    padding: 32px 8px;
    gap: 8px;
    color: ${p=>p.theme.colors.textSecondary};
`;

const PAGE_SIZE = 10;
export default function Catalog() {
    const { t } = useTranslation('home.v2');
    const registry = useEntityRegistry();
    const [page,setPage] = useState(1);
    const [search,setSearch] = useState('');
    const [query,setQuery] = useState('');
    const {loading,error,data,refetch} = useGetSearchResultsForMultipleCardsQuery({
        variables:{input:{types:[EntityType.Dataset],query:query || '*',start:(page-1)*PAGE_SIZE,count:PAGE_SIZE,
            orFilters:[{and:[{field:'platform',values:[ICEBERG_PLATFORM]}]}]},skipSiblingsSearch:true},
    });
    const results = data?.searchAcrossEntities;
    const datasets = results?.searchResults.map(({entity})=>entity).filter(entity=>entity.type===EntityType.Dataset) ?? [];
    const searchLabel = t('lakehouse.find','Find an Iceberg dataset');
    return <Panel><Stack>
        <Heading>
            <Stack><h2>{t('lakehouse.catalog','Iceberg catalog')}</h2>
                <Muted>{t('lakehouse.inventory','Datasets visible in DataHub, including tables without health observations.')}</Muted>
            </Stack>
            <form onSubmit={event=>{event.preventDefault();setPage(1);setQuery(search.trim());}}>
                <Line><div><input aria-label={searchLabel} type="search" placeholder={searchLabel} value={search} onChange={event=>setSearch(event.target.value)}/></div>
                    <Button type="submit" variant="outline">{t('lakehouse.search','Search')}</Button></Line>
            </form>
        </Heading>
        {loading && <Loader />}
        {error && <Line role="alert">{t('lakehouse.catalogError','Unable to load the catalog.')}<Button onClick={()=>refetch()}>{t('lakehouse.retry','Retry')}</Button></Line>}
        {!loading && !error && (!datasets.length ? <Empty>
            <Icon icon={Database} size="xl" />
            <strong>{query ? t('lakehouse.noMatch','No matching Iceberg datasets') : t('lakehouse.emptyCatalog','No Iceberg datasets found')}</strong>
            <Muted>{query ? t('lakehouse.searchAgain','Try a different dataset name.') : t('lakehouse.emptyHelp','Ingest Iceberg metadata to explore table health from the catalog.')}</Muted>
        </Empty> : <Table rowKey="urn" data={datasets} columns={[
            {title:'Dataset',key:'dataset',render:entity=><Link to={registry.getEntityUrl(EntityType.Dataset,entity.urn)}>{('name' in entity && entity.name) || entity.urn}</Link>},
            {title:'DataHub URN',key:'urn',render:entity=><Muted>{entity.urn}</Muted>},
            {title:'Operations',key:'link',render:entity=><Link to={getEntityPath(EntityType.Dataset,entity.urn,registry,false,false,EntityTabPath.OPERATIONS)}>{t('lakehouse.open','View health')}</Link>},
        ]}/>)}
        {results && results.total>PAGE_SIZE && <Pagination total={results.total} currentPage={page} itemsPerPage={PAGE_SIZE} onPageChange={setPage}/>}
    </Stack></Panel>;
}
