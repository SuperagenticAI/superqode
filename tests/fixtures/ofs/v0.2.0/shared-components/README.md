# OFS 0.2.0 shared components fixture

A local worker extends a shared worker, and a blueprint stage imports a shared
blueprint. SuperQode has no shared component source, so validation reports
`shared_component.unresolved` for both references instead of dropping them.
