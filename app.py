from flask import Flask, render_template              # get Flask

app = Flask(__name__)                # create your website

@app.route("/")                      # for the home page...
def home():                          # ...run this function              
    return render_template("home.html")

@app.route("/donate")
def donate():
    return render_template("donate.html")