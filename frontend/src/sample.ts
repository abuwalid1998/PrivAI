export const SAMPLE = `Customer,Account,Balance,Country,Notes
Ahmad Khalil,123456789,4500,Palestine,Ahmad Khalil asked about a new card
Sara Ahmad,987654321,3200,Palestine,Prefers email: sara.ahmad@example.com
Omar Haddad,556677889,2900,Jordan,
Layla Nasser,223344556,3900,Palestine,Call after 3 pm on +970 599 123 456
Yousef Darwish,667788990,4100,Jordan,
Rania Odeh,778899001,87500,Palestine,Large deposit on 12/03/2026
`
export const sampleFile = () => new File([SAMPLE], 'sample-customers.csv')
