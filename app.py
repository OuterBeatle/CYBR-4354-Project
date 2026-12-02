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
    return pd.read_excel(content)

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

st.sidebar.header('Interactive filters')
if date_col:
    years = sorted(work['_year'].dropna().astype(int).unique().tolist())
    chosen_years = st.sidebar.multiselect('Submission year', years, default=years)
    work = work[work['_year'].isin(chosen_years)]
else:
    st.sidebar.warning('No Breach Submission Date column found; year filter unavailable.')
for column, label in [(state_col,'State'), (type_col,'Breach type'), (entity_col,'Covered entity type'), (associate_col,'Business associate'), (location_col,'Information location')]:
    if column:
        options = sorted(work[column].dropna().astype(str).unique().tolist())
        if len(options) <= 150:
            selected = st.sidebar.multiselect(label, options)
            if selected:
                work = work[work[column].astype(str).isin(selected)]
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

st.subheader('Visualization 4: Scale of reported breaches')
if count_col:
    valid = work[work['_affected'].notna()]
    st.plotly_chart(px.histogram(valid, x='_affected', nbins=30, title='Distribution of individuals affected', labels={'_affected':'Individuals affected'}), use_container_width=True)
else:
    st.info('An Individuals Affected column is needed for this chart.')

st.subheader('Explore records')
st.dataframe(work.drop(columns=[c for c in ['_date','_year','_affected'] if c in work], errors='ignore'), use_container_width=True)
st.download_button('Download filtered data (CSV)', data=work.drop(columns=[c for c in ['_date','_year','_affected'] if c in work], errors='ignore').to_csv(index=False).encode('utf-8'), file_name='filtered_hhs_breaches.csv', mime='text/csv')
st.info('For your final project: select the two most relevant interactive features and three visualizations, and explain how they answer your assigned risk management question. Do not infer causal relationships or breach probabilities from report counts.')
