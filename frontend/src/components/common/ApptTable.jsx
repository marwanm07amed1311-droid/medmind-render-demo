import { Link } from 'react-router-dom'
import { Table, Badge } from './ui'
import { providers, doctors, byId } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import { fmtDate, fmt12 } from '../../utils/format'

// Shared appointment table (patient, provider, doctor and reception views all read the same demo state).
// Worklist pattern: date/time in Mono, doctor with specialty underneath, status chip (icon + word).
// The provider column is shown only when the rows span more than one provider.
export default function ApptTable({ rows, actions, showPatient, profileBase, empty = 'No appointments', emptyAction }) {
  const multiProvider = new Set(rows.map(a => a.providerId)).size > 1 || !showPatient
  const name = a => byId(patients, a.patientId)?.name || a.patientName
  const cols = [
    ...(showPatient
      ? [{
          h: 'Patient',
          render: a => (
            <span style={{ display: 'grid' }}>
              {profileBase ? <Link className="pl" to={profileBase + a.patientId}>{name(a)}</Link> : <b>{name(a)}</b>}
              <span className="mu mono"><bdi>{a.patientId}</bdi></span>
            </span>
          )
        }]
      : []),
    ...(multiProvider
      ? [{
          h: 'Provider',
          render: a => (
            <span style={{ display: 'grid' }}>
              <span>{byId(providers, a.providerId)?.name}</span>
              {a.branch && <span className="mu">{a.branch}</span>}
            </span>
          )
        }]
      : []),
    {
      h: 'Doctor',
      render: a => {
        const d = byId(doctors, a.doctorId)
        return (
          <span style={{ display: 'grid' }}>
            <span>{d?.name}</span>
            <span className="mu">{d?.specialty}</span>
          </span>
        )
      }
    },
    {
      h: 'Date & time',
      render: a => (
        <span style={{ display: 'grid', whiteSpace: 'nowrap' }} className="tn">
          <span className="mono" style={{ fontSize: 14 }}><bdi>{fmtDate(a.date)}</bdi></span>
          <span className="mu mono"><bdi>{fmt12(a.time)}</bdi></span>
        </span>
      )
    },
    { h: 'Visit', render: a => <Badge className="type">{a.visit}</Badge> },
    { h: 'Status', render: a => <Badge>{a.status}</Badge> },
    ...(actions ? [{ h: 'Actions', render: actions }] : [])
  ]
  return (
    <Table
      cols={cols}
      rows={[...rows].sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time))}
      empty={empty}
      emptyAction={emptyAction}
    />
  )
}
