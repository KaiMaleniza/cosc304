docker compose up -d --build
docker compose ps
docker compose down

http://localhost/

Signed-in customers' shopping carts are saved in SQL Server and restored on
their next login. Guest carts remain in the browser session until login.

Customers sign in with their customer account. Administrators sign in with
`admin` / `admin`; administrators can view all orders, process shipments, and
open the sales report, and view/update warehouse stock and inventory prices,
while customer-only pages require a customer account.
For local development, set `ADMIN_USERNAME` and `ADMIN_PASSWORD` to override
the default administrator credentials.

Customers can create an account from the login page, then edit their name and
contact/address details from the customer page. Login username and password
are not editable through the profile form.

Admins can ship eligible orders directly from the all-orders page. The list
shows which orders are already shipped; insufficient inventory prevents
shipment and leaves stock unchanged.
