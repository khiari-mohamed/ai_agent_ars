from app.db.repositories.ticket_repo import columns_from_info


def test_columns_from_info_maps_calling_number_to_ticket_phone() -> None:
    columns = columns_from_info({"telephone": "+21670123456"})

    assert columns == {"assure_telephone": "+21670123456"}
