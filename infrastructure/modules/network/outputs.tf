output "subnet_aks_id" {
  value = azurerm_subnet.aks.id
  # Le cluster attend que le NSG soit posé sur son sous-réseau.
  depends_on = [azurerm_subnet_network_security_group_association.aks]
}

output "subnet_db_id" {
  value = azurerm_subnet.db.id
  # La base attend que le NSG, le peering et les liens DNS soient en place.
  depends_on = [
    azurerm_subnet_network_security_group_association.db,
    azurerm_virtual_network_peering.vers_donnees,
    azurerm_virtual_network_peering.vers_application,
  ]
}

output "zone_dns_id" {
  value = azurerm_private_dns_zone.postgres.id
  depends_on = [
    azurerm_private_dns_zone_virtual_network_link.application,
    azurerm_private_dns_zone_virtual_network_link.donnees,
  ]
}
