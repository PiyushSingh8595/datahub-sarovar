import { Icon } from '@components';
import { ChartBar } from '@phosphor-icons/react/dist/csr/ChartBar';
import { ClockCounterClockwise } from '@phosphor-icons/react/dist/csr/ClockCounterClockwise';
import { Files } from '@phosphor-icons/react/dist/csr/Files';
import { HardDrives } from '@phosphor-icons/react/dist/csr/HardDrives';
import { Lightbulb } from '@phosphor-icons/react/dist/csr/Lightbulb';
import { Rows } from '@phosphor-icons/react/dist/csr/Rows';
import { SlidersHorizontal } from '@phosphor-icons/react/dist/csr/SlidersHorizontal';
import { SquaresFour } from '@phosphor-icons/react/dist/csr/SquaresFour';
import { Table } from '@phosphor-icons/react/dist/csr/Table';
import { Users } from '@phosphor-icons/react/dist/csr/Users';
import { Wrench } from '@phosphor-icons/react/dist/csr/Wrench';
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, useLocation, useRouteMatch } from 'react-router-dom';
import styled from 'styled-components';

import { NoPageFound } from '@app/sharedV2/NoPageFound';
import { PageRoutes } from '@conf/Global';

import Catalog from './Catalog';
import Workspace from './Workspace';
import { Line, Muted, Stack, Surface } from './layout';
import { isPage, Page, pages } from './views';

const icons = {overview:SquaresFour,tables:Table,partitions:Rows,snapshots:ClockCounterClockwise,
    manifests:Files,storage:HardDrives,queries:ChartBar,users:Users,insights:Lightbulb,maintenance:Wrench,policies:SlidersHorizontal};

const Shell = styled(Surface)`
    display: grid;
    grid-template-columns: 232px minmax(0,1fr);
    align-items: start;
    @media (max-width: 1050px) {display:block;}
`;

const Menu = styled.nav`
    position: sticky;
    top: 0;
    display: grid;
    gap: 3px;
    padding: 24px 12px;
    border-right: 1px solid ${p=>p.theme.colors.border};
    min-height: 100%;
    align-content: start;
    h2 {padding: 0 10px 16px;}
    a {
        display:flex;
        gap: 10px;
        color: ${p=>p.theme.colors.textSecondary};
        align-items:center;
        border-radius: 6px;
        padding: 10px;
        font-weight: 600;
        font-size: 14px;
    }
    a:hover {background:${p=>p.theme.colors.bgHover};}
    a.active {background:${p=>p.theme.colors.bgSelectedSubtle}; color:${p=>p.theme.colors.textSelected};}
    @media (max-width:1050px) {
        display:flex;
        position:static;
        overflow-x:auto;
        white-space:nowrap;
        padding:12px;
        border-bottom:1px solid ${p=>p.theme.colors.border};
        min-height:0;
        h2 {display:none;}
    }
`;

const Content = styled(Stack)`
    padding: 24px;
    gap: 20px;
`;

export default function LakehousePage() {
    const { t } = useTranslation('home.v2');
    const { search } = useLocation();
    const match = useRouteMatch<{page?:string}>({path:`${PageRoutes.LAKEHOUSE}/:page?`,exact:true});
    const page = match?.params.page ?? 'overview';
    if (!match || !isPage(page)) return <NoPageFound />;
    const title = t('navLinks.lakehouse','Lakehouse Operations');
    return <Shell>
        <Menu aria-label={title}>
            <h2>{title}</h2>
            {(Object.keys(pages) as Page[]).map(key =>
                <NavLink key={key} to={`${PageRoutes.LAKEHOUSE}/${key}`} isActive={()=>page === key}>
                    <Icon icon={icons[key]} size="md" />{pages[key]}
                </NavLink>)}
        </Menu>
        <Content>
            <Stack>
                <Line><Link to={PageRoutes.LAKEHOUSE}>{title}</Link><Muted>/</Muted><Muted>{pages[page]}</Muted></Line>
                <h1>{pages[page]}</h1>
            </Stack>
            <Workspace key={page + search} view={page} />
            {(page === 'overview' || page === 'tables') && <Catalog />}
        </Content>
    </Shell>;
}
