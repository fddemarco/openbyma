"""The watchlist part of My instruments, in the app database."""

import sqlmodel

from app import db, models


class WatchlistStore:
    def __init__(self, session: sqlmodel.Session, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    def all(self) -> list[models.WatchedInstrumentRead]:
        rows = self.session.exec(
            sqlmodel.select(models.WatchedInstrument)
            .where(models.WatchedInstrument.user_id == self.user_id)
            .order_by(sqlmodel.col(models.WatchedInstrument.id))
        ).all()
        return [models.WatchedInstrumentRead.model_validate(row) for row in rows]

    def add(self, body: models.WatchedInstrumentCreate) -> models.WatchedInstrumentRead:
        symbol = body.symbol.strip().upper()
        existing = self.session.exec(
            sqlmodel.select(models.WatchedInstrument).where(
                models.WatchedInstrument.symbol == symbol,
                models.WatchedInstrument.user_id == self.user_id,
            )
        ).first()
        row = existing or models.WatchedInstrument(symbol=symbol, user_id=self.user_id)
        row.market = body.market
        row.note = body.note
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return models.WatchedInstrumentRead.model_validate(row)

    def delete(self, row_id: int) -> bool:
        row = db.owned(self.session, models.WatchedInstrument, row_id, self.user_id)
        if row is None:
            return False
        self.session.delete(row)
        self.session.commit()
        return True
