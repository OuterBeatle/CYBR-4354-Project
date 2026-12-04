from io import BytesIO
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title='HHS Healthcare Breach Dashboard', layout='wide')
st.title('HHS Healthcare Breach Dashboard')
st.caption('Shared starter template | Cyber Risk Management | Public HHS OCR breach reports')
FILENAME = 'hhs_breaches.xlsx'  # Change this only if your workbook has a different name.

@st.cache_data
def load_excel(content):
    return pd.read_excel(BytesIO(content))

uploaded = st.sidebar.file_uploader('Optional: upload an Excel workbook', type='xlsx')
if uploaded:
    content = uploaded.getvalue()
elif Path(FILENAME).exists():
    content = Path(FILENAME).read_bytes()
else:
    st.info(f'Add {FILENAME} to the same GitHub repository as app.py, or upload it in the sidebar.')
    st.stop()
try:
    df = load_excel(content)
except Exception as e:
    st.error(f'Unable to read Excel: {e}')
    st.stop()
df.columns = [str(c).strip() for c in df.columns]
if df.empty or df.columns.duplicated().any():
    st.error('Workbook is empty or has duplicate column names. Check the Excel file.')
    st.stop()

def find_col(*names):
    normalized = {''.join(c.lower().split()).replace('_',''): c for c in df.columns}
    for name in names:
        key = ''.join(name.lower().split()).replace('_','')
        if key in normalized:
            return normalized[key]
    return None

date_col = find_col('Breach Submission Date', 'Submission Date')
state_col = find_col('State')
type_col = find_col('Type of Breach', 'Breach Type')
count_col = find_col('Individuals Affected', 'Number of Individuals Affected')
entity_col = find_col('Covered Entity Type', 'Entity Type')
associate_col = find_col('Business Associate Present', 'Business Associate Involved')
location_col = find_col('Location of Breached Information', 'Location of Breach')

work = df.copy()
if date_col:
    work['_date'] = pd.to_datetime(work[date_col], errors='coerce')
    work['_year'] = work['_date'].dt.year
if count_col:
    work['_affected'] = pd.to_numeric(work[count_col].astype(str).str.replace(',','',regex=False), errors='coerce')

# ---------------------------------------------------------------------------
# Interactive filters (sidebar)
# ---------------------------------------------------------------------------
st.sidebar.header('Interactive filters')
if date_col:
    years = sorted(work['_year'].dropna().astype(int).unique().tolist())
    chosen_years = st.sidebar.multiselect('Submission year', years, default=years)
    work = work[work['_year'].isin(chosen_years)]
else:
    st.sidebar.warning('No Breach Submission Date column found; year filter unavailable.')

# Option lists below are built from the year-filtered data, so each dropdown keeps a
# stable list no matter how the other filters are set.
option_source = work

# Filter by breach type (multiselect; every type is selected by default).
if type_col:
    type_options = sorted(option_source[type_col].dropna().astype(str).unique().tolist())
    chosen_types = st.sidebar.multiselect('Breach type', type_options, default=type_options)
    if len(chosen_types) < len(type_options):
        work = work[work[type_col].astype(str).isin(chosen_types)]
else:
    st.sidebar.warning('No Type of Breach column found; breach type filter unavailable.')

# Dropdown filters (single choice, "All" = no filter).
for column, label in [(state_col, 'State'), (entity_col, 'Covered entity type'), (associate_col, 'Business associate'), (location_col, 'Information location')]:
    if column:
        options = sorted(option_source[column].dropna().astype(str).unique().tolist())
        if 0 < len(options) <= 150:
            selected = st.sidebar.selectbox(label, ['All'] + options)
            if selected != 'All':
                work = work[work[column].astype(str) == selected]
        else:
            st.sidebar.caption(f'{label} dropdown hidden: it has more than 150 distinct values.')

if count_col:
    maximum = int(max(0, work['_affected'].max())) if work['_affected'].notna().any() else 0
    minimum = st.sidebar.number_input('Minimum individuals affected', min_value=0, max_value=maximum, value=0, step=500)
    work = work[work['_affected'].ge(minimum)]

st.subheader('Summary')
a,b,c = st.columns(3)
a.metric('Matching breach reports', f'{len(work):,}')
b.metric('Individuals affected (sum of reports)', f"{work['_affected'].sum():,.0f}" if count_col else 'Not available')
c.metric('Total records in workbook', f'{len(df):,}')
st.caption('Individuals affected is a sum across reports, not necessarily unique people. Report counts do not measure breach probability.')
if work.empty:
    st.warning('No records match the selected filters. Change the filters to continue.')
    st.stop()

# st.subheader('Visualization 1: Compare categories')
# category_options = [x for x in [type_col, state_col, entity_col, associate_col, location_col] if x]
# if category_options:
#     category = st.selectbox('Group breach reports by', category_options)
#     counts = work[category].fillna('Not reported').astype(str).value_counts().head(20).rename_axis('Category').reset_index(name='Reports')
#     st.plotly_chart(px.bar(counts, x='Category', y='Reports', title='Number of reported breaches'), use_container_width=True)
# else:
#     st.info('No recognized categorical columns available.')
st.subheader('Visualization 1: Breach size distribution')
valid_sizes = work[work['_affected'].gt(0)] if count_col else work.iloc[0:0]
if valid_sizes.empty:
    st.info('An Individuals Affected column with positive values is needed for this chart.')
else:
    percentile = st.slider('Define large breach as percentile of people affected', min_value=50, max_value=99, value=90, step=1, key='large_breach_percentile',
                           help='Percentile is calculated across the reports that match the current filters.')
    sizes = valid_sizes['_affected']
    threshold = float(np.percentile(sizes, percentile))
    is_large = sizes >= threshold

    m1, m2, m3 = st.columns(3)
    m1.metric('Large-breach cutoff', f'{threshold:,.0f} people')
    m2.metric('Large breaches', f'{int(is_large.sum()):,} of {len(sizes):,} reports')
    m3.metric('Share of people affected', f'{sizes[is_large].sum() / sizes.sum():.1%}')

    # Log-spaced bins (4 per power of ten) because breach sizes are extremely right-skewed.
    log_sizes = np.log10(sizes)
    low, high = int(np.floor(log_sizes.min())), int(np.ceil(log_sizes.max()))
    if high == low:
        high += 1
    edges = np.linspace(low, high, (high - low) * 4 + 1)
    centers, widths = (edges[:-1] + edges[1:]) / 2, np.diff(edges)
    small_counts, _ = np.histogram(log_sizes[~is_large], bins=edges)
    large_counts, _ = np.histogram(log_sizes[is_large], bins=edges)

    def short(v):
        v = float(v)
        for cutoff, suffix in [(1e9, 'B'), (1e6, 'M'), (1e3, 'K')]:
            if v >= cutoff:
                return f'{v / cutoff:,.3g}{suffix}'
        return f'{v:,.3g}'

    ranges = [f'{short(10 ** a)} to {short(10 ** b)}' for a, b in zip(edges[:-1], edges[1:])]
    fig = go.Figure()
    for label, bar_counts, color in [('Below cutoff', small_counts, '#7f9bb5'), (f'Large breach (≥ percentile {percentile})', large_counts, '#c0392b')]:
        fig.add_bar(x=centers, y=bar_counts, width=widths, name=label, marker_color=color, customdata=ranges,
                    hovertemplate='%{customdata} individuals<br>%{y} breaches<extra>' + label + '</extra>')
    fig.add_vline(x=np.log10(max(threshold, 1)), line_dash='dash', line_color='black',
                  annotation_text=f'Percentile {percentile}: {threshold:,.0f}', annotation_position='top right')
    tick_exponents = list(range(low, high + 1))
    fig.update_layout(barmode='stack', bargap=0.05, title='Number of breaches by number of individuals affected (log scale)',
                      xaxis=dict(title='Individuals affected (log scale)', tickmode='array', tickvals=tick_exponents, ticktext=[short(10 ** e) for e in tick_exponents]),
                      yaxis_title='Number of breaches', legend=dict(orientation='h', y=-0.25))
    st.plotly_chart(fig, use_container_width=True, key='viz1_size_histogram')
    st.caption('The x-axis is logarithmic: each step right is a tenfold increase in individuals affected. Percentiles are calculated on the reports matching the current filters, so changing a filter can move the cutoff.')

st.subheader('Visualization 2: Report counts by state')
if state_col:
    state_counts = (
        work[state_col]
        .dropna()
        .astype(str)
        .str.strip()
        .str.upper()
        .value_counts()
        .rename_axis('State')
        .reset_index(name='Reports')
    )
    if state_counts.empty:
        st.info('No state values are available for the selected filters.')
    else:
        state_map = px.choropleth(
            state_counts,
            locations='State',
            locationmode='USA-states',
            color='Reports',
            scope='usa',
            color_continuous_scale='Reds',
            labels={'Reports': 'Reports', 'State': 'State'},
            title='Number of reported breaches by state',
        )
        st.plotly_chart(state_map, use_container_width=True)
else:
    st.info('A State column is needed for this visualization.')

st.subheader('Visualization 3: Share of reports by breach type')
if type_col:
    types = work[type_col].fillna('Not reported').astype(str).str.strip()
    split_types = st.checkbox(
        'Split combined breach types (a report can count toward several types)',
        value=False,
        key='split_breach_types',
        help='HHS lists some breaches under multiple types, e.g. "Hacking/IT Incident, Unauthorized Access/Disclosure".'
    )
    if split_types:
        types = types.str.split(',').explode().str.strip()

    type_counts = (
        types.value_counts()
        .rename_axis('Breach type')
        .reset_index(name='Reports')
    )
    type_counts['Percent'] = type_counts['Reports'] / type_counts['Reports'].sum() * 100

    pie = px.pie(
        type_counts,
        names='Breach type',
        values='Reports',
        title='Percentage of reports by type of breach',
        custom_data=['Percent'],
    )
    pie.update_traces(
        textposition='inside',
        textinfo='percent',
        hovertemplate='%{label}<br>%{value:,} reports (%{customdata[0]:.1f}%)<extra></extra>',
    )
    pie.update_layout(legend=dict(orientation='v', x=1.02, y=0.5))
    st.plotly_chart(pie, use_container_width=True, key='viz3_breach_type_pie')
    if split_types:
        st.caption('Percentages are the share of breach-type mentions, so they can exceed the number of reports when a report lists several types.')
    else:
        st.caption('Combined entries (multiple types in one report) appear as their own slices unless you split them above.')
else:
    st.info('A Type of Breach column is needed for this chart.')

st.subheader('Visualization 4: Geographic view of individuals affected')
if state_col and count_col:
    geo = work[work['_affected'].notna() & work[state_col].notna()].copy()
    geo['State'] = geo[state_col].astype(str).str.strip().str.upper()
    metric_choice = st.radio('Map metric', ['Total individuals affected', 'Median breach size', 'Largest single breach'],
                             horizontal=True, key='geo_metric')
    agg_func = {'Total individuals affected': 'sum', 'Median breach size': 'median', 'Largest single breach': 'max'}[metric_choice]
    use_log = st.checkbox('Log color scale (a few very large breaches would otherwise wash out the map)', value=True, key='geo_log')
    if geo.empty:
        st.info('No state and individuals-affected values are available for the selected filters.')
    else:
        by_state = geo.groupby('State').agg(Value=('_affected', agg_func), Reports=('_affected', 'size')).reset_index()
        by_state['Color'] = np.log10(by_state['Value'].clip(lower=1)) if use_log else by_state['Value']
        geo_map = px.choropleth(
            by_state,
            locations='State',
            locationmode='USA-states',
            color='Color',
            scope='usa',
            color_continuous_scale='Oranges',
            hover_data={'Value': ':,.0f', 'Reports': ':,', 'Color': False},
            labels={'Value': metric_choice, 'Reports': 'Reports'},
            title=f'{metric_choice} by state',
        )
        if use_log:
            lo, hi = int(np.floor(by_state['Color'].min())), int(np.ceil(by_state['Color'].max()))
            if hi == lo:
                hi += 1
            ticks = list(range(lo, hi + 1))
            geo_map.update_layout(coloraxis_colorbar=dict(title=metric_choice, tickmode='array', tickvals=ticks,
                                                          ticktext=[f'{10 ** t:,.0f}' for t in ticks]))
        else:
            geo_map.update_layout(coloraxis_colorbar=dict(title=metric_choice))
        st.plotly_chart(geo_map, use_container_width=True, key='viz4_geo_map')
        st.caption('Calculated across the reports matching the current filters. Individuals affected is summed across reports, not unique people. States with no matching reports are left blank.')
else:
    st.info('A State column and an Individuals Affected column are needed for this map.')

# ---------------------------------------------------------------------------
# Comparison tool
# ---------------------------------------------------------------------------
st.subheader('Comparison tool')
st.caption('Pick a category and two of its values to compare side by side. It uses the records that match the sidebar filters, so a sidebar filter on the same category limits which values appear here.')
compare_dims = {label: col for label, col in [('State', state_col), ('Breach type', type_col), ('Covered entity type', entity_col), ('Business associate', associate_col)] if col}
if date_col:
    compare_dims['Submission year'] = '_year'
if not compare_dims:
    st.info('No recognized categorical columns available for comparison.')
else:
    dim_label = st.selectbox('Compare by', list(compare_dims))
    dim_col = compare_dims[dim_label]
    cmp = work.copy()
    raw = cmp[dim_col].dropna()
    if dim_col == '_year':
        raw = raw.astype(int)
    cmp['_group'] = raw.astype(str)
    group_options = cmp['_group'].value_counts().index.tolist()  # most common first
    if dim_col == '_year':
        group_options = sorted(group_options)
    if len(group_options) < 2:
        st.info(f'The filtered data has fewer than two {dim_label.lower()} values to compare. Loosen the sidebar filters.')
    else:
        left, right = st.columns(2)
        group_a = left.selectbox('Group A', group_options, index=0)
        group_b = right.selectbox('Group B', group_options, index=1)
        if group_a == group_b:
            st.warning('Pick two different values to compare.')
        else:
            def summarize(g):
                out = {'Reports': len(g), 'Share of matching reports': len(g) / len(work)}
                if count_col:
                    out['Individuals affected (sum)'] = g['_affected'].sum()
                    out['Median breach size'] = g['_affected'].median()
                    out['Largest single breach'] = g['_affected'].max()
                return out

            def fmt(key, value):
                if pd.isna(value):
                    return '—'
                return f'{value:.1%}' if key.startswith('Share') else f'{value:,.0f}'

            stats_a = summarize(cmp[cmp['_group'] == group_a])
            stats_b = summarize(cmp[cmp['_group'] == group_b])
            rows = []
            for key in stats_a:
                va, vb = stats_a[key], stats_b[key]
                ratio = '—' if pd.isna(va) or pd.isna(vb) or va == 0 else f'{vb / va:.2f}×'
                rows.append({'Metric': key, group_a: fmt(key, va), group_b: fmt(key, vb), 'B ÷ A': ratio})
            st.table(pd.DataFrame(rows).set_index('Metric'))

            if date_col and dim_col != '_year':
                both = cmp[cmp['_group'].isin([group_a, group_b]) & cmp['_year'].notna()]
                yearly = both.groupby(['_year', '_group']).size().reset_index(name='Reports')
                yearly['_year'] = yearly['_year'].astype(int)
                trend_fig = px.line(yearly, x='_year', y='Reports', color='_group', markers=True,
                                    labels={'_year': 'Year', '_group': dim_label},
                                    title=f'Reports per submission year: {group_a} vs {group_b}')
                trend_fig.update_xaxes(dtick=1)
                st.plotly_chart(trend_fig, use_container_width=True, key='compare_trend')
            st.caption('Individuals affected is a sum across reports, not necessarily unique people. B ÷ A shows how many times larger Group B is than Group A.')

# ---------------------------------------------------------------------------
# Sortable data table
# ---------------------------------------------------------------------------
st.subheader('Explore records (sortable data table)')
display_cols = [c for c in work.columns if c not in ('_date', '_year', '_affected')]
sort_keys = {c: k for c, k in [(count_col, '_affected'), (date_col, '_date')] if c}  # sort numbers and dates as numbers and dates
s1, s2, s3 = st.columns([2, 1, 1])
sort_by = s1.selectbox('Sort by', display_cols, index=display_cols.index(count_col) if count_col else 0)
order = s2.radio('Order', ['Descending', 'Ascending'], horizontal=True)
rows_to_show = s3.number_input('Rows to show', min_value=1, max_value=len(work), value=min(100, len(work)), step=10)
ordered = work.sort_values(
    sort_keys.get(sort_by, sort_by),
    ascending=(order == 'Ascending'),
    na_position='last',
    key=lambda s: s.astype(str).where(s.notna()) if s.dtype == object else s,
)
shown = ordered.head(int(rows_to_show))[display_cols]
st.dataframe(shown, use_container_width=True)
st.caption(f'Showing {len(shown):,} of {len(ordered):,} matching reports, sorted by {sort_by} ({order.lower()}). You can also click any column header in the table to re-sort the rows shown.')
st.download_button('Download filtered data (CSV)', data=ordered[display_cols].to_csv(index=False).encode('utf-8'), file_name='filtered_hhs_breaches.csv', mime='text/csv')
st.info('For your final project: select the two most relevant interactive features and three visualizations, and explain how they answer your assigned risk management question. Do not infer causal relationships or breach probabilities from report counts.')
