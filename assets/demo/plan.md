# Plan: re-routing desk

- Gold tables (parcels per depot per day, routes, depots) are replicated into Postgres every night; the desk app reads them.
- A routing engine owned by another team writes re-route proposals into a table in our database. Each proposal moves some parcels from one depot to another.
- Dispatchers accept or reject proposals in the app. An accepted proposal should change the numbers they see straight away, before the nightly load reflects it.
- A pallet is wrapped at the origin depot and cannot be opened on the way.
- Each accepted proposal gets a reference number that is printed on the transfer sheet handed to the driver. Dispatchers can undo an acceptance.
- Depot managers must only see their own depot.
