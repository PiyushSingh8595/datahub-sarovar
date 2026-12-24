import styled from 'styled-components';

export const Surface = styled.div`
    height: 100%;
    min-width: 0;
    overflow: auto;
    background: ${p=>p.theme.colors.bg};
    color: ${p=>p.theme.colors.text};
    font-size: 14px;
    line-height: 1.5;
    border-radius: 8px;
    h1, h2, h3 { color: inherit; margin: 0; font-weight: 700; }
    h1 { font-size: 22px; }
    h2 { font-size: 16px; }
    h3 { font-size: 14px; }
    a { color: ${p=>p.theme.colors.hyperlinks}; }
    a:focus-visible, input:focus-visible, select:focus-visible, summary:focus-visible {
        outline: 2px solid ${p=>p.theme.colors.borderFocused};
        outline-offset: 2px;
    }
    input:not([type=checkbox]), select {
        background: ${p=>p.theme.colors.bgInput};
        border: 1px solid ${p=>p.theme.colors.borderInput};
        border-radius: 6px;
        color: inherit;
        padding: 6px 10px;
        font: inherit;
        min-width: 0;
        width: 100%;
        height: 36px;
    }
    label {display: grid; gap: 4px; font-size: 13px;}
    summary { cursor: pointer; font-weight: 600; }
`;

export const Stack = styled.div`
    display: flex;
    flex-direction: column;
    gap: 16px;
    min-width: 0;
`;

export const Line = styled.div`
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
`;

export const Heading = styled(Line)`
    justify-content: space-between;
`;

export const Muted = styled.span`
    color: ${p=>p.theme.colors.textSecondary};
    font-size: 13px;
    overflow-wrap: anywhere;
`;

export const Panel = styled.section`
    background: ${p=>p.theme.colors.bg};
    border: 1px solid ${p=>p.theme.colors.border};
    border-radius: 8px;
    padding: 16px;
    min-width: 0;
    overflow-wrap: anywhere;
    & > h2, & > h3 { margin-bottom: 12px; }
`;

export const Notice = styled(Heading)`
    padding: 14px 16px;
    background: ${p=>p.theme.colors.bgSurfaceInfo};
    color: ${p=>p.theme.colors.textOnSurfaceInformation};
    border-radius: 6px;
    font-size: 14px;
`;

export const Grid = styled.div`
    display: grid;
    grid-template-columns: repeat(auto-fit,minmax(min(180px,100%),1fr));
    gap: 12px;
    align-items: stretch;
`;

export const WideGrid = styled(Grid)`
    grid-template-columns: repeat(auto-fit,minmax(min(340px,100%),1fr));
    align-items: stretch;
`;

export const Scroll = styled.div`
    max-width: 100%;
    overflow-x: auto;
`;
