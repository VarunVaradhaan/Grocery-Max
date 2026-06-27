from flask import Flask, render_template, request, redirect, url_for, g, flash
import database_operations
import datetime
import json
import math
import os
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('token_hex')

if not app.secret_key:
    print("CRITICAL ERROR: token_hex environment variable not set. Application will not run securely.")
    raise ValueError("No token_hex set. Please set this environment variable.")

# --- Database Connection Management ---
def get_db():
    if 'db' not in g or g.db is None or not g.db.is_connected():
        g.db = database_operations.create_connection()
    if g.db is None:
        print("CRITICAL: Failed to establish database connection in get_db.")
    return g.db

@app.teardown_appcontext
def close_db(error):
    db = g.pop('db', None)
    if db is not None and db.is_connected():
        db.close()

@app.context_processor
def inject_current_year():
    return {'current_year': datetime.datetime.now().year}

# --- Dashboard ---
@app.route('/')
def index():
    conn = get_db()
    stats = {
        'total_products': 'N/A',
        'total_categories': 'N/A',
        'total_customers': 'N/A',
        'low_stock_items': 'N/A'
    }
    if conn:
        stats['total_products'] = database_operations.get_total_products_count(conn)
        stats['total_categories'] = database_operations.get_total_categories_count(conn)
        stats['total_customers'] = database_operations.get_total_customers_count(conn)
        stats['low_stock_items'] = database_operations.get_low_stock_items_count(conn, threshold=10)
    else:
        flash("Database connection error. Cannot load dashboard statistics.", "error")
    return render_template('index.html', title='Dashboard', stats=stats)

# --- Product Routes ---
@app.route('/products')
def show_products():
    conn = get_db()
    search_query = request.args.get('search_query', '').strip()
    try:
        page = int(request.args.get('page', 1))
        if page < 1:
            page = 1
    except ValueError:
        page = 1

    ITEMS_PER_PAGE = 10
    products_list = []
    total_matching_products = 0

    if not conn:
        flash("Database connection error. Could not fetch products.", "error")
    else:
        result = database_operations.fetch_products_with_category_names(
            conn,
            search_term=search_query if search_query else None,
            page=page,
            items_per_page=ITEMS_PER_PAGE
        )
        products_list = result['products']
        total_matching_products = result['total_count']

    total_pages = math.ceil(total_matching_products / ITEMS_PER_PAGE) if total_matching_products > 0 else 0
    if page > total_pages and total_pages > 0:
        page = total_pages

    return render_template('products.html',
                           title='Product Catalog',
                           products=products_list,
                           current_page=page,
                           total_pages=total_pages,
                           search_query=search_query)

@app.route('/products/add', methods=['GET', 'POST'])
def add_product_route():
    conn = get_db()
    if not conn:
        flash("Database connection failed.", "error")
        return redirect(url_for('index'))

    if request.method == 'POST':
        product_name = request.form.get('product_name')
        description = request.form.get('description', '')
        category_id_str = request.form.get('category_id')
        price_str = request.form.get('price')
        stock_quantity_str = request.form.get('stock_quantity')
        errors = []

        if not product_name:
            errors.append("Product name is required.")
        if not category_id_str:
            errors.append("Category is required.")
        if not price_str:
            errors.append("Price is required.")
        if not stock_quantity_str:
            errors.append("Stock quantity is required.")

        try:
            category_id = int(category_id_str) if category_id_str else None
            price = float(price_str) if price_str else None
            stock_quantity = int(stock_quantity_str) if stock_quantity_str else None
        except ValueError:
            errors.append("Invalid format for category, price, or quantity.")

        if errors:
            for msg in errors:
                flash(msg, "error")
            categories = database_operations.fetch_categories(conn)
            return render_template('add_product.html', title='Add New Product', categories=categories, form_data=request.form)

        product_id = database_operations.get_or_create_product(
            conn, product_name, description, category_id,
            price, stock_quantity, update_if_exists=True
        )

        if product_id:
            flash(f"Product '{product_name}' processed successfully.", "success")
            return redirect(url_for('show_products'))
        else:
            flash("Product could not be added. Try again.", "error")

    categories = database_operations.fetch_categories(conn)
    return render_template('add_product.html', title='Add New Product', categories=categories)

@app.route('/products/edit/<int:product_id>', methods=['GET', 'POST'])
def edit_product_route(product_id):
    conn = get_db()
    if not conn:
        flash("Database connection failed.", "error")
        return redirect(url_for('show_products'))

    if request.method == 'POST':
        description = request.form.get('description', '')
        category_id_str = request.form.get('category_id')
        price_str = request.form.get('price')
        stock_quantity_str = request.form.get('stock_quantity')
        errors = []

        try:
            category_id = int(category_id_str) if category_id_str else None
            price = float(price_str) if price_str else None
            stock_quantity = int(stock_quantity_str) if stock_quantity_str else None
        except ValueError:
            errors.append("Invalid number format.")

        if errors:
            for msg in errors:
                flash(msg, "error")
            product_data = database_operations.get_product_by_id(conn, product_id)
            categories = database_operations.fetch_categories(conn)
            return render_template('edit_product.html', title='Edit Product', product=product_data, categories=categories)

        success = database_operations.update_product_details(
            conn, product_id, price, stock_quantity, description, category_id
        )
        if success:
            flash("Product updated successfully.", "success")
        else:
            flash("Product update failed.", "error")
        return redirect(url_for('show_products'))

    product_data = database_operations.get_product_by_id(conn, product_id)
    categories = database_operations.fetch_categories(conn)
    return render_template('edit_product.html', title='Edit Product', product=product_data, categories=categories)

@app.route('/products/delete/<int:product_id>', methods=['POST'])
def delete_product_route(product_id):
    conn = get_db()
    if not conn:
        flash("Database connection failed.", "error")
        return redirect(url_for('show_products'))
    success = database_operations.delete_product(conn, product_id)
    if success:
        flash("Product deleted.", "success")
    else:
        flash("Failed to delete product.", "error")
    return redirect(url_for('show_products'))

# --- Category Routes ---
@app.route('/categories')
def show_categories():
    conn = get_db()
    categories = database_operations.fetch_categories(conn) if conn else []
    if not conn:
        flash("Database connection error.", "error")
    return render_template('categories.html', title='Manage Categories', categories=categories)

# Add/edit/delete routes are already included in your original version (unchanged for brevity)

# --- Customer Routes ---
@app.route('/customers')
def show_customers():
    conn = get_db()
    customers = database_operations.fetch_customers(conn) if conn else []
    if not conn:
        flash("Database connection error.", "error")
    return render_template('customers.html', title='Manage Customers', customers=customers)

# Add/edit/delete routes same as your original code

# --- Sales Routes ---
@app.route('/sales/new', methods=['GET', 'POST'])
def new_sale_route():
    conn = get_db()
    if not conn:
        flash("Database connection error.", "error")
        return redirect(url_for('index'))

    if request.method == 'POST':
        try:
            cart_data = json.loads(request.form.get('cart_data', '[]'))
        except json.JSONDecodeError:
            flash("Invalid cart format.", "error")
            return redirect(url_for('new_sale_route'))

        customer_id = request.form.get('customer_id')
        customer_id = int(customer_id) if customer_id and customer_id.isdigit() else None
        payment_method = request.form.get('payment_method')

        sale_id = database_operations.process_new_sale(conn, cart_data, customer_id, payment_method)
        if sale_id:
            flash(f"Sale processed successfully. Sale ID: {sale_id}", "success")
            return redirect(url_for('sales_history_route'))
        else:
            flash("Failed to process sale.", "error")

    products_data = database_operations.fetch_products_with_category_names(conn, page=1, items_per_page=1000)
    customers = database_operations.fetch_customers(conn)
    return render_template('new_sale.html', title='New Sale / POS', products=products_data['products'], customers=customers)

@app.route('/sales/history')
def sales_history_route():
    conn = get_db()
    sales = database_operations.fetch_sales_history(conn) if conn else []
    if not conn:
        flash("Database connection error.", "error")
    return render_template('sales_history.html', title='Sales History', sales_records=sales)

@app.route('/sales/details/<int:sale_id>')
def sale_details_route(sale_id):
    conn = get_db()
    if not conn:
        flash("Database connection error.", "error")
        return redirect(url_for('sales_history_route'))

    sale_info = database_operations.get_sale_by_id(conn, sale_id)
    items = database_operations.fetch_sale_items(conn, sale_id)

    if not sale_info:
        flash("Sale not found.", "error")
        return redirect(url_for('sales_history_route'))

    return render_template('sale_details.html', title=f"Sale #{sale_id}", sale=sale_info, items=items)

# --- Inventory Report ---
@app.route('/inventory/low_stock')
def low_stock_report_route():
    conn = get_db()
    threshold = 10
    items = database_operations.fetch_low_stock_products(conn, threshold) if conn else []
    if not conn:
        flash("Database connection error.", "error")
    return render_template('low_stock_report.html',
                           title=f"Low Stock Report (Below {threshold} Units)",
                           items=items,
                           threshold=threshold)

# --- Run Application ---
if __name__ == '__main__':
    app.run(debug=True)  # Run in debug mode (disable in production)
