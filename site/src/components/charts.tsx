/** The table behind a chart, for readers who cannot see it and for everyone who wants the numbers. */
export function ChartData({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="chart-data">
      <summary>Numbers behind this chart</summary>
      <div className="table-wrap mt-1 !max-h-[20rem]">
        <table className="data">
          <caption>{caption}</caption>
          <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </details>
  )
}
