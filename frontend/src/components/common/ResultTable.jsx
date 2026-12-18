// Laboratory result table (doc 16 §1 "Clinical", DEC-14).
// Values, units and ranges are rendered exactly as issued, in IBM Plex Mono and ink.
// A flag (e.g. H, L) is shown only if the report carries one, as an ink outline — never red;
// the critical-flag colour is unassigned until clinical sign-off (CLIN-01). No interpretation is derived.
// Until the report schema (DEC-14) lands, analyte rows are sample data and labelled as such.
export default function ResultTable({ results = [], empty = 'No result values on this report.' }) {
  if (!results.length) return <div className="card"><p className="mu">{empty}</p></div>
  return (
    <div className="card tw">
      <table className="cards">
        <caption className="sr-only">Result values as issued</caption>
        <thead>
          <tr>
            <th scope="col">Test</th>
            <th scope="col" className="num">Value</th>
            <th scope="col">Unit</th>
            <th scope="col">Reference range</th>
            <th scope="col">Flag</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r, i) => (
            <tr key={r.test + i}>
              <td data-label="Test"><b style={{ fontWeight: 500 }}>{r.test}</b></td>
              <td data-label="Value" className="num"><span style={{ fontSize: 15, fontWeight: 500 }}><bdi>{r.value}</bdi></span></td>
              <td data-label="Unit"><span className="mono" style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}><bdi>{r.unit}</bdi></span></td>
              <td data-label="Reference range"><span className="mono" style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}><bdi>{r.range}</bdi></span></td>
              <td data-label="Flag">
                {r.flag
                  ? <span className="mono" style={{ display: 'inline-block', padding: '0 6px', borderRadius: 4, boxShadow: 'inset 0 0 0 1.5px var(--clinical-flag)', fontWeight: 600, fontSize: 12.5 }} aria-label={`Flag ${r.flag}, as issued`}>{r.flag}</span>
                  : <span className="mu" aria-label="No flag">—</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="table-foot">
        <span className="tag" dir="ltr">SAMPLE DATA</span>
        <span className="helper">Values as issued by the laboratory. Ask your doctor what they mean for you.</span>
      </div>
    </div>
  )
}
